from __future__ import annotations

import ctypes
import logging
import os
import signal
import subprocess
import threading
import time
from datetime import datetime
from typing import Any

from . import paths, storage, winutil

log = logging.getLogger("zhss.processes")

if os.name == "nt":
    _kernel32 = ctypes.windll.kernel32
    _kernel32.OpenProcess.restype = ctypes.c_void_p
    _kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    _kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    _kernel32.GetExitCodeProcess.restype = ctypes.c_int
    _kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong),
    ]
    _kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int


def _basename(path_str: str) -> str:
    """Lowercased file name of a path, separator-agnostic (works off-Windows too)."""
    return str(path_str or "").replace("\\", "/").rsplit("/", 1)[-1].lower()


def _command_image_name(command: str) -> str:
    """Best-effort exe name from a list2cmdline-style command string."""
    text = (command or "").strip()
    if not text:
        return ""
    if text.startswith('"'):
        first = text.split('"', 2)[1]
    else:
        first = text.split(" ", 1)[0]
    return _basename(first)


def _process_image_name(pid: int) -> str:
    """Image file name of a process; "" when unavailable."""
    if os.name != "nt" or not pid:
        return ""
    try:
        handle = _kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            size = ctypes.c_ulong(1024)
            buf = ctypes.create_unicode_buffer(size.value)
            if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return _basename(buf.value)
        finally:
            _kernel32.CloseHandle(handle)
    except Exception:
        return ""
    return ""


class _ExternalProcess:
    """Popen-like wrapper for a process adopted after a toolbox restart."""

    def __init__(self, pid: int) -> None:
        self.pid = int(pid)

    def poll(self):
        if not self.pid:
            return 1
        if os.name != "nt":
            try:
                os.kill(self.pid, 0)
                return None
            except OSError:
                return 1
        handle = _kernel32.OpenProcess(0x1000, False, self.pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return 1
        try:
            code = ctypes.c_ulong(0)
            if not _kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return 1
            return None if code.value == 259 else int(code.value)
        finally:
            _kernel32.CloseHandle(handle)


class ProcessRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[int, dict[str, Any]] = {}
        self._file = paths.DATA_DIR / "processes.json"

    def _save(self) -> None:
        try:
            items = [
                {k: item.get(k) for k in ("pid", "tool_id", "name", "command", "mode", "admin", "started_at")}
                for item in self._items.values()
            ]
            storage.save_json_atomic(self._file, {"version": 1, "processes": items}, backup=False)
        except Exception:
            log.exception("cannot persist process registry")

    def load_persisted(self) -> None:
        """Adopt processes that survived the previous toolbox process.

        The sidebar/stop buttons are driven by this registry; without adoption a
        toolbox restart would forget tools that are still running.
        """
        data = storage.load_json(self._file, {})
        items = data.get("processes") if isinstance(data, dict) else []
        if not isinstance(items, list):
            return
        changed = False
        with self._lock:
            for item in items:
                if not isinstance(item, dict):
                    continue
                try:
                    pid = int(item.get("pid") or 0)
                except (TypeError, ValueError):
                    continue
                if pid <= 0 or pid in self._items:
                    continue
                proc = _ExternalProcess(pid)
                if proc.poll() is not None:
                    continue
                # Guard against PID reuse: an unrelated process that took over
                # the recorded PID must not be adopted as a running tool.  If
                # either name is unknown, keep the old adopt-anyway behavior.
                expected = _command_image_name(str(item.get("command") or ""))
                actual = _process_image_name(pid)
                if expected and actual and expected != actual:
                    log.info("skip stale pid %s (image %s != expected %s)", pid, actual, expected)
                    continue
                self._items[pid] = {
                    "pid": pid,
                    "tool_id": str(item.get("tool_id") or ""),
                    "name": str(item.get("name") or "工具"),
                    "command": str(item.get("command") or ""),
                    "mode": str(item.get("mode") or ""),
                    "admin": bool(item.get("admin")),
                    "started_at": str(item.get("started_at") or datetime.now().isoformat(timespec="seconds")),
                    "popen": proc,
                }
                changed = True
        if changed:
            log.info("adopted %d running tool process(es)", len(self._items))
        self._save()

    def register(self, tool_id: str, name: str, popen: Any,
                 command: str = "", mode: str = "", admin: bool = False) -> None:
        with self._lock:
            self._items[popen.pid] = {
                "pid": popen.pid,
                "tool_id": tool_id,
                "name": name,
                "command": command,
                "mode": mode,
                "admin": bool(admin),
                "started_at": datetime.now().isoformat(timespec="seconds"),
                "popen": popen,
            }
            self._save()

    def release_all_jobs(self) -> int:
        """Detach running tools from our Job Objects before the app exits.

        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE is used for the "stop" button; if the
        process just exits with the handles open, Windows would also kill every
        tool on "仅退出工具箱".  Closing the handles without killing is the
        documented "keep tools running" behaviour; the next launch re-adopts
        the still-running PIDs from processes.json.
        """
        released = 0
        with self._lock:
            for item in self._items.values():
                popen = item.get("popen")
                release = getattr(popen, "release", None)
                if release is None:
                    continue
                try:
                    release()
                    released += 1
                except Exception:
                    log.exception("failed to release job handle for pid %s", item.get("pid"))
        if released:
            log.info("released %d job handle(s); running tools stay alive", released)
        return released

    def cleanup(self) -> None:
        with self._lock:
            dead = []
            for pid, item in self._items.items():
                try:
                    if item["popen"].poll() is not None:
                        dead.append(pid)
                except Exception:
                    dead.append(pid)
            for pid in dead:
                item = self._items.pop(pid, None)
                if item:
                    release = getattr(item["popen"], "release", None)
                    if release:
                        try:
                            release()
                        except Exception:
                            pass
            if dead:
                self._save()

    def list(self) -> list[dict[str, Any]]:
        self.cleanup()
        with self._lock:
            return [
                {
                    "pid": item["pid"],
                    "tool_id": item["tool_id"],
                    "name": item["name"],
                    "command": item["command"],
                    "mode": item["mode"],
                    "admin": item.get("admin", False),
                    "started_at": item["started_at"],
                }
                for item in self._items.values()
            ]

    def running_tool_ids(self) -> set[str]:
        return {item["tool_id"] for item in self.list()}

    def has_running(self) -> bool:
        return bool(self.list())

    def has_running_fast(self) -> bool:
        """Cheap check for the mouse-hook callback (no polling or file I/O)."""
        with self._lock:
            return bool(self._items)

    def stop_pid(self, pid: int) -> bool:
        try:
            if os.name == "nt":
                res = subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    creationflags=0x08000000,
                )
                return res.returncode == 0
            os.kill(pid, signal.SIGTERM)
            time.sleep(0.3)
            try:
                os.kill(pid, 0)
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
            return True
        except Exception:
            return False

    @staticmethod
    def _wait_gone(popen: Any, timeout: float) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if popen.poll() is not None:
                    return True
            except Exception:
                return True
            time.sleep(0.1)
        try:
            return popen.poll() is not None
        except Exception:
            return False

    @staticmethod
    def _wait_pid_gone(pid: int, timeout: float) -> bool:
        probe = _ExternalProcess(pid)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if probe.poll() is not None:
                return True
            time.sleep(0.2)
        return probe.poll() is not None

    def stop_tool(self, tool_id: str) -> tuple[int, int, bool]:
        """Stop all processes of a tool; return (stopped, failed, uac_cancelled).

        Normal processes: close the Job Object handle when present (kills the
        whole tree incl. detached children), then fall back to taskkill /T.
        Admin processes need an elevated taskkill, which raises a UAC prompt.
        """
        pids = [item["pid"] for item in self.list() if item["tool_id"] == tool_id]
        count = 0
        failed = 0
        cancelled = False
        for pid in pids:
            with self._lock:
                item = self._items.get(pid)
                popen = item["popen"] if item else None
                is_admin = bool(item.get("admin")) if item else False
            killed = False
            if popen is not None and hasattr(popen, "kill_tree"):
                try:
                    popen.kill_tree()
                    killed = self._wait_gone(popen, 2.5)
                except Exception:
                    killed = False
            if not killed:
                if is_admin and os.name == "nt":
                    try:
                        winutil.shell_execute_runas("taskkill.exe", "/F /T /PID " + str(pid))
                    except RuntimeError as exc:
                        if "取消" in str(exc):
                            cancelled = True
                        failed += 1
                        continue
                    killed = self._wait_pid_gone(pid, 3.0)
                else:
                    killed = self.stop_pid(pid)
            if killed:
                count += 1
                with self._lock:
                    self._items.pop(pid, None)
            else:
                failed += 1
        if pids:
            self._save()
        return count, failed, cancelled


registry = ProcessRegistry()
