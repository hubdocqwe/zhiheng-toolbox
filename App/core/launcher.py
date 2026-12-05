from __future__ import annotations

import ctypes
import os
import shlex
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import config, paths, processes, winutil
from .env import runtime
from .jarinfo import inspect_jar

CREATE_NEW_CONSOLE = 0x00000010 if os.name == "nt" else 0
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_JOB_KILL_ON_CLOSE = 0x2000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9

# Java2D's Direct3D/DirectDraw pipelines can corrupt Swing colours on some
# Windows GPUs (Burp showed a pink/grey background that turned bright yellow
# after a repaint).  GDI software rendering is the reliable fallback; the
# flags are harmless for non-Swing jars and can be overridden by a tool's own
# jvm_args with the same -D key.
JAVA_RENDER_ARGS = ("-Dsun.java2d.d3d=false", "-Dsun.java2d.noddraw=true")


def _with_java_render_args(args: list[str]) -> list[str]:
    out = list(args)
    existing = {a.split("=", 1)[0].strip().lower() for a in out if a.startswith("-D")}
    for flag in JAVA_RENDER_ARGS:
        key = flag.split("=", 1)[0].lower()
        if key not in existing:
            out.append(flag)
            existing.add(key)
    return out

if os.name == "nt":
    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", ctypes.c_ulong),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.c_ulong),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", ctypes.c_ulong),
            ("UIRestrictionsClass", ctypes.c_ulong),
            ("IOCounters", _IO_COUNTERS),
        ]

    class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32_job = ctypes.windll.kernel32
    _kernel32_job.CreateJobObjectW.restype = ctypes.c_void_p
    _kernel32_job.CreateJobObjectW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    _kernel32_job.SetInformationJobObject.restype = ctypes.c_int
    _kernel32_job.SetInformationJobObject.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong,
    ]
    _kernel32_job.AssignProcessToJobObject.restype = ctypes.c_int
    _kernel32_job.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _kernel32_job.OpenProcess.restype = ctypes.c_void_p
    _kernel32_job.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    _kernel32_job.CloseHandle.argtypes = [ctypes.c_void_p]


def _create_job(pid: int) -> int | None:
    """Put a just-started tool process into a Job Object.

    With JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, closing our job handle later
    terminates the tool AND every child it spawned (Electron helpers tend to
    break away from the process tree, which is why taskkill /T alone could
    miss them).  Best effort: returns None when the job cannot be created.
    """
    if os.name != "nt" or not pid:
        return None
    try:
        kernel32 = ctypes.windll.kernel32
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = _JOB_KILL_ON_CLOSE
        if not kernel32.SetInformationJobObject(
                job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                ctypes.byref(info), ctypes.sizeof(info)):
            kernel32.CloseHandle(job)
            return None
        proc = kernel32.OpenProcess(0x0101, False, int(pid))  # SET_QUOTA | TERMINATE
        if not proc:
            kernel32.CloseHandle(job)
            return None
        try:
            if not kernel32.AssignProcessToJobObject(job, proc):
                kernel32.CloseHandle(job)
                return None
        finally:
            kernel32.CloseHandle(proc)
        return job
    except Exception:
        return None


class JobTreeProcess:
    """Popen wrapper that owns the tool's Job Object handle.

    poll()/pid delegate to the wrapped Popen; kill_tree()/release() close the
    job handle, which Windows uses to terminate the whole process tree.
    """

    def __init__(self, popen: "subprocess.Popen", job: int) -> None:
        self._popen = popen
        self._job = job
        self.pid = popen.pid

    def poll(self):
        return self._popen.poll()

    def kill_tree(self) -> None:
        job, self._job = self._job, None
        if job:
            ctypes.windll.kernel32.CloseHandle(job)

    def release(self) -> None:
        self.kill_tree()


def split_args(text: str) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    try:
        return [p.strip('"') for p in shlex.split(text, posix=False)]
    except ValueError:
        return text.split()


def _bat_escape(text: str) -> str:
    return text.replace("%", "%%")


def _expand_args(args: list[str], extra: dict[str, str] | None = None) -> list[str]:
    return [paths.expand_vars(arg, extra) for arg in args]


def _expand_cwd(raw: str, extra: dict[str, str] | None = None) -> Path | None:
    if not raw:
        return None
    expanded = paths.expand_vars(raw, extra).replace("\\", "/")
    p = Path(expanded)
    if not p.is_absolute():
        p = paths.APP_ROOT / p
    return p


def _q(value: str) -> str:
    text = str(value)
    if not text:
        return '""'
    if any(ch in text for ch in ' \t'):
        return '"' + text.replace('"', '\\"') + '"'
    return text


def display_command(tool: dict[str, Any]) -> str:
    """Build a human-readable launch command without starting anything."""
    tool_type = tool.get("type") or "exe"
    if tool_type == "url":
        return tool.get("url") or ""
    tool_path = paths.resolve_path(tool.get("path") or "")
    if not tool_path:
        return ""
    args = split_args(tool.get("program_args") or tool.get("params") or "")
    jvm = split_args(tool.get("jvm_args") or "")
    extra = {"PYTHON_HOME": str(paths.PYTHON_DIR)}
    if tool_type == "py":
        py = runtime.python_path()
        argv = [str(py or "python"), str(tool_path)] + [paths.expand_vars(a, extra) for a in args]
    elif tool_type == "jar":
        configured = str(tool.get("runtime") or "auto")
        version = None
        if configured.startswith("java") and configured[4:].isdigit():
            version = int(configured[4:])
        java = runtime.java_path(version, gui=False) if version else None
        home = runtime.java_home(version) if version else None
        extra["JAVA_HOME"] = str(home or "")
        jvm = [paths.expand_vars(a, extra) for a in jvm]
        if not any(a.startswith("-Dfile.encoding=") for a in jvm):
            jvm = ["-Dfile.encoding=UTF-8"] + jvm
        jvm = _with_java_render_args(jvm)
        argv = [str(java or "java")] + jvm + ["-jar", str(tool_path)] + [
            paths.expand_vars(a, extra) for a in args
        ]
    elif tool_type == "bat":
        argv = ["cmd.exe", "/c", str(tool_path)] + args
    elif tool_type == "ps1":
        argv = ["powershell.exe", "-File", str(tool_path)] + args
    elif tool_type == "vbs":
        argv = ["wscript.exe", str(tool_path)] + args
    elif tool_type == "lnk":
        argv = ["start", "", str(tool_path)] + args
    else:
        argv = [str(tool_path)] + args
    return " ".join(_q(a) for a in argv)


def _write_wrapper(tool_id: str, cwd: Path, argv: list[str], console: bool) -> Path:
    paths.RUN_DIR.mkdir(parents=True, exist_ok=True)
    wrapper = paths.RUN_DIR / f"{tool_id}.cmd"
    cmdline = subprocess.list2cmdline(argv)
    lines = [
        "@echo off",
        "chcp 65001 >nul",
        f'cd /d "{_bat_escape(str(cwd))}"',
        _bat_escape(cmdline),
    ]
    if not console:
        lines.append("exit /b")
    text = "\r\n".join(lines) + "\r\n"
    try:
        wrapper.write_text(text, encoding="utf-8")
    except UnicodeEncodeError:
        wrapper.write_text(text, encoding="gb18030")
    return wrapper


def _cwd_for(tool: dict[str, Any], tool_path: Path | None) -> Path:
    custom = paths.resolve_path(tool.get("cwd") or "")
    if custom and custom.exists():
        return custom
    if tool_path:
        return tool_path.parent
    return paths.APP_ROOT


def build_plan(tool: dict[str, Any], params_override: str | None = None) -> dict[str, Any]:
    tool_type = tool.get("type") or "exe"
    tool_path = paths.resolve_path(tool.get("path") or "")
    if tool_type not in {"url", "lnk"} and (not tool_path or not tool_path.exists()):
        raise FileNotFoundError(f"工具路径不存在：{tool_path or tool.get('path') or '空'}")

    cwd = _cwd_for(tool, tool_path)
    run_mode = tool.get("run_mode") or "auto"
    if run_mode == "auto":
        run_mode = "console" if tool_type in {"py", "bat", "ps1"} else "gui"
    console = run_mode == "console"
    keep_console = bool(config.load_settings().get("launch", {}).get("keep_console", True))

    program_args = split_args(tool.get("program_args") or tool.get("params") or "")
    if params_override:
        program_args += split_args(params_override)
    jvm_args = split_args(tool.get("jvm_args") or "")

    env = runtime.env_for("base")
    runtime_version: int | None = None
    argv: list[str] = []
    display = ""
    mode = "console" if console else "gui"
    warning = ""

    if tool_type == "py":
        py = runtime.pythonw_path() if not console else runtime.python_path()
        if not py:
            raise RuntimeError("未找到 Python 运行时")
        env = runtime.env_for("python")
        extra = {"PYTHON_HOME": str(paths.PYTHON_DIR)}
        program_args = _expand_args(program_args, extra)
        custom_cwd = _expand_cwd(tool.get("cwd") or "", extra)
        if custom_cwd and custom_cwd.exists():
            cwd = custom_cwd
        argv = [str(py), str(tool_path)] + program_args
    elif tool_type == "jar":
        configured = str(tool.get("runtime") or "auto")
        if configured.startswith("java") and configured[4:].isdigit():
            # Curated tools carry an explicit Java version; trust it and avoid
            # opening large jars (Burp is 700MB) just to read class versions.
            java_version = int(configured[4:])
        else:
            info = inspect_jar(tool_path)
            req = int(info.get("java") or 8)
            java_version = runtime.choose_java(req)
        java = runtime.java_path(java_version, gui=not console)
        if not java:
            raise RuntimeError(f"未找到 Java {java_version} 运行时")
        env = runtime.env_for("java", java_version)
        runtime_version = java_version
        home = runtime.java_home(java_version)
        extra = {"JAVA_HOME": str(home or ""), "PYTHON_HOME": str(paths.PYTHON_DIR)}
        program_args = _expand_args(program_args, extra)
        jvm_args = _expand_args(jvm_args, extra)
        custom_cwd = _expand_cwd(tool.get("cwd") or "", extra)
        if custom_cwd and custom_cwd.exists():
            cwd = custom_cwd
        if not any(a.startswith("-Dfile.encoding=") for a in jvm_args):
            jvm_args = ["-Dfile.encoding=UTF-8"] + jvm_args
        jvm_args = _with_java_render_args(jvm_args)
        argv = [str(java)] + jvm_args + ["-jar", str(tool_path)] + program_args
    elif tool_type == "exe":
        program_args = _expand_args(program_args)
        argv = [str(tool_path)] + program_args
    elif tool_type == "bat":
        configured = str(tool.get("runtime") or "")
        if configured.startswith("java") and configured[4:].isdigit():
            java_version = int(configured[4:])
            env = runtime.env_for("java", java_version)
            runtime_version = java_version
            home = runtime.java_home(java_version)
            extra = {"JAVA_HOME": str(home or ""), "PYTHON_HOME": str(paths.PYTHON_DIR)}
            program_args = _expand_args(program_args, extra)
            custom_cwd = _expand_cwd(tool.get("cwd") or "", extra)
            if custom_cwd and custom_cwd.exists():
                cwd = custom_cwd
        else:
            program_args = _expand_args(program_args)
        argv = ["cmd.exe", "/c", str(tool_path)] + program_args
        console = True
    elif tool_type == "ps1":
        program_args = _expand_args(program_args)
        argv = [
            "powershell.exe", "-NoExit", "-ExecutionPolicy", "Bypass",
            "-File", str(tool_path),
        ] + program_args
        console = True
    elif tool_type == "vbs":
        program_args = _expand_args(program_args)
        argv = ["wscript.exe", str(tool_path)] + program_args
        console = False
    elif tool_type == "lnk":
        return {"special": "lnk", "path": str(tool_path), "cwd": cwd, "mode": "gui"}
    elif tool_type == "url":
        return {"special": "url", "url": tool.get("url") or "", "mode": "web"}
    else:
        raise RuntimeError(f"不支持的工具类型：{tool_type}")

    wrapper = None
    if console and keep_console and tool_type != "ps1":
        wrapper = _write_wrapper(tool["id"], cwd, argv, console=True)
        argv = ["cmd.exe", "/k", str(wrapper)]
    elif console and tool_type == "bat":
        wrapper = _write_wrapper(tool["id"], cwd, argv, console=False)
        argv = ["cmd.exe", "/c", str(wrapper)]

    flags = CREATE_NEW_CONSOLE if console else 0
    display = subprocess.list2cmdline(argv)
    return {
        "special": "",
        "argv": argv,
        "cwd": cwd,
        "env": env,
        "console": console,
        "flags": flags,
        "wrapper": wrapper,
        "command": display,
        "mode": mode,
        "runtime_version": runtime_version,
        "type": tool_type,
        "warning": warning,
    }


class _ShellProcess:
    """Process wrapper for an elevated process started through ShellExecuteEx."""

    def __init__(self, pid: int) -> None:
        self.pid = int(pid)

    def poll(self):
        if os.name != "nt" or not self.pid:
            return 0
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, self.pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return 1
        try:
            code = ctypes.c_ulong(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return 1
            return None if code.value == 259 else int(code.value)
        finally:
            kernel32.CloseHandle(handle)


if os.name == "nt":
    _kernel32 = ctypes.windll.kernel32
    _kernel32.OpenProcess.restype = ctypes.c_void_p
    _kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    _kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    _kernel32.GetExitCodeProcess.restype = ctypes.c_int
    _kernel32.CloseHandle.argtypes = [ctypes.c_void_p]


def _shell_execute_runas(plan: dict[str, Any], tool: dict[str, Any],
                         before_windows: set[int] | None = None) -> dict[str, Any]:
    if os.name != "nt":
        raise RuntimeError("管理员启动仅支持 Windows")
    argv = plan["argv"]
    try:
        pid = winutil.shell_execute_runas(
            argv[0], subprocess.list2cmdline(argv[1:]), str(plan["cwd"]))
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"管理员启动失败：{exc}")
    if pid:
        processes.registry.register(
            tool["id"], tool.get("name") or "工具", _ShellProcess(pid),
            command=plan["command"], mode=plan["mode"], admin=True,
        )
    if os.name == "nt" and before_windows is not None:
        threading.Thread(
            target=winutil.focus_new_window,
            args=(before_windows, 25.0),
            daemon=True,
        ).start()
    return {"ok": True, "pid": pid, "command": plan["command"], "mode": plan["mode"], "admin": True,
            "warning": plan.get("warning") or ""}


def launch(tool: dict[str, Any], params_override: str | None = None, admin: bool = False) -> dict[str, Any]:
    plan = build_plan(tool, params_override)
    special = plan.get("special")
    if special == "url":
        url = plan.get("url") or ""
        if not url:
            raise RuntimeError("网页地址为空")
        # Prefer the toolbox's own WebView2 window, then an Edge app window
        # (no address bar), then the default browser.
        try:
            site_host = urlsplit(url).hostname or ""
        except ValueError:
            site_host = ""
        if os.name == "nt" and winutil.open_native_window(
                url, tool.get("name") or "网页", storage_key=site_host):
            return {"ok": True, "pid": 0, "command": url, "mode": "web", "admin": False,
                    "window": True, "native": True}
        if os.name == "nt" and winutil.open_url_window(url):
            return {"ok": True, "pid": 0, "command": url, "mode": "web", "admin": False,
                    "window": True}
        webbrowser.open(url)
        return {"ok": True, "pid": 0, "command": url, "mode": "web", "admin": False}
    if special == "lnk":
        target = plan.get("path")
        if os.name == "nt":
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["open", target])
        return {"ok": True, "pid": 0, "command": target, "mode": "gui", "admin": False}

    before_windows = set(winutil.visible_windows().keys()) if os.name == "nt" else set()
    if admin:
        return _shell_execute_runas(plan, tool, before_windows)

    try:
        popen = subprocess.Popen(
            plan["argv"],
            cwd=str(plan["cwd"]),
            env=plan["env"],
            creationflags=plan["flags"],
            shell=False,
        )
    except OSError as exc:
        if getattr(exc, "winerror", 0) == 740:
            raise RuntimeError("该工具需要管理员权限，请使用“管理员运行”") from exc
        raise
    tracked = popen
    if os.name == "nt":
        job = _create_job(popen.pid)
        if job:
            tracked = JobTreeProcess(popen, job)
    processes.registry.register(
        tool["id"], tool.get("name") or "工具", tracked,
        command=plan["command"], mode=plan["mode"],
    )
    if os.name == "nt":
        # Tool windows are often created behind the always-on-top toolbox
        # window; bring the new window forward once it appears.
        threading.Thread(
            target=winutil.focus_new_window,
            args=(before_windows, 25.0),
            daemon=True,
        ).start()
    return {
        "ok": True,
        "pid": popen.pid,
        "command": plan["command"],
        "mode": plan["mode"],
        "admin": False,
        "runtime_version": plan.get("runtime_version"),
        "warning": plan.get("warning") or "",
    }


def open_folder(path: str | Path) -> None:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(str(p))
    if p.is_file():
        p = p.parent
    if os.name == "nt":
        before = set(winutil.visible_windows().keys())
        os.startfile(str(p))  # type: ignore[attr-defined]
        threading.Thread(
            target=winutil.focus_new_window, args=(before,), daemon=True
        ).start()
    else:
        subprocess.Popen(["open", str(p)])


def reveal(path: str | Path) -> None:
    p = Path(path)
    if os.name == "nt":
        subprocess.Popen(["explorer.exe", "/select,", str(p)])
    else:
        subprocess.Popen(["open", "-R", str(p)])


def open_terminal(path: str | Path, shell: str = "cmd") -> None:
    p = Path(path)
    if p.is_file():
        p = p.parent
    if os.name != "nt":
        subprocess.Popen(["open", "-a", "Terminal", str(p)])
        return
    if shell == "powershell":
        safe = str(p).replace("'", "''")
        argv = ["powershell.exe", "-NoExit", "-Command", f"Set-Location -LiteralPath '{safe}'"]
    else:
        argv = ["cmd.exe", "/k", f'cd /d "{p}"']
    before = set(winutil.visible_windows().keys())
    subprocess.Popen(argv, cwd=str(p), creationflags=CREATE_NEW_CONSOLE)
    needles = ("powershell.exe",) if shell == "powershell" else ("cmd.exe",)
    # The console is often created behind the toolbox window; raise it
    # without blocking the HTTP response.
    threading.Thread(
        target=winutil.focus_terminal_window,
        args=(before, needles),
        daemon=True,
    ).start()
