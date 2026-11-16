from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import config, paths
from .jarinfo import choose_version

JAVA_VERSIONS = [8, 11, 17, 21, 25]
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _flags() -> int:
    return _CREATE_NO_WINDOW


def run_capture(argv: list[str], env: dict[str, str] | None = None, timeout: int = 12) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            creationflags=_flags(),
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except FileNotFoundError:
        return 127, "", "not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except Exception as exc:
        return 1, "", repr(exc)


class RuntimeManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._status: dict[str, Any] | None = None
        self._status_at = 0.0

    def refresh(self) -> None:
        with self._lock:
            self._status = None
            self._status_at = 0.0

    def _settings(self) -> dict[str, Any]:
        return config.load_settings()

    def _runtime_setting(self, key: str, default: str) -> Path | None:
        settings = self._settings()
        value = (settings.get("runtime") or {}).get(key) or default
        p = paths.resolve_path(value)
        return p

    def python_path(self) -> Path | None:
        p = self._runtime_setting("python", "runtime/python3/python.exe")
        if p and p.is_file():
            return p
        candidate = paths.PYTHON_DIR / ("python.exe" if os.name == "nt" else "python")
        if candidate.is_file():
            return candidate
        found = shutil.which("python") or shutil.which("python3")
        if found:
            return Path(found)
        if sys.executable and Path(sys.executable).is_file():
            return Path(sys.executable)
        return None

    def pythonw_path(self) -> Path | None:
        p = self.python_path()
        if not p:
            return None
        if p.name.lower() == "python.exe":
            w = p.with_name("pythonw.exe")
            if w.is_file():
                return w
        if p.name.lower() == "pythonw.exe":
            return p
        return p

    def java_home(self, version: int) -> Path | None:
        key = f"java{version}"
        p = self._runtime_setting(key, f"runtime/Java_path/Java_{version}_win")
        if p:
            if p.name.lower() == "bin" and (p / "java.exe").exists():
                p = p.parent
            if (p / "bin" / "java.exe").exists() or (p / "bin" / "java").exists():
                return p
        default = paths.JAVA_DIR / f"Java_{version}_win"
        if (default / "bin" / "java.exe").exists() or (default / "bin" / "java").exists():
            return default
        return None

    def java_path(self, version: int, gui: bool = False) -> Path | None:
        home = self.java_home(version)
        if home:
            exe = home / "bin" / ("javaw.exe" if gui and os.name == "nt" else "java.exe")
            if exe.is_file():
                return exe
            exe = home / "bin" / "java"
            if exe.is_file():
                return exe
        return None

    def detect_python(self) -> dict[str, Any]:
        p = self.python_path()
        info = {"path": str(p) if p else "", "exists": bool(p and p.is_file()), "version": "", "source": ""}
        if p and p.is_file():
            try:
                info["source"] = "bundled" if paths.is_inside_root(str(p)) else "system"
            except Exception:
                info["source"] = "system"
            code, out, err = run_capture([str(p), "-c", "import sys; print(sys.version.split()[0])"], timeout=10)
            if code == 0 and out.strip():
                info["version"] = out.strip().splitlines()[-1]
            else:
                code, out, err = run_capture([str(p), "-V"], timeout=10)
                info["version"] = (out or err).strip().replace("Python ", "")
        return info

    def detect_java(self, version: int) -> dict[str, Any]:
        home = self.java_home(version)
        exe = self.java_path(version, gui=False)
        info = {
            "version": version,
            "home": str(home) if home else "",
            "path": str(exe) if exe else "",
            "exists": bool(exe and exe.is_file()),
            "bundled": bool(home and paths.is_inside_root(str(home))),
            "label": "",
        }
        if exe and exe.is_file():
            code, out, err = run_capture([str(exe), "-version"], timeout=10)
            text = (err or out).strip()
            m = re.search(r'version "([^"]+)"', text)
            if m:
                info["label"] = m.group(1)
        return info

    def detect_all(self, force: bool = False) -> dict[str, Any]:
        with self._lock:
            if not force and self._status is not None and time.time() - self._status_at < 25:
                return self._status
            python = self.detect_python()
            java = {str(v): self.detect_java(v) for v in JAVA_VERSIONS}
            available = [v for v in JAVA_VERSIONS if java[str(v)]["exists"]]
            status = {
                "runtime_dir": str(paths.RUNTIME_DIR),
                "python": python,
                "java": java,
                "available_java": available,
                "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            self._status = status
            self._status_at = time.time()
            return status

    def choose_java(self, required: int) -> int:
        status = self.detect_all()
        available = status.get("available_java") or []
        if not available:
            return max(required, 8)
        return choose_version(required, available)

    def env_for(self, kind: str, java_version: int | None = None) -> dict[str, str]:
        env = dict(os.environ)
        env["TOOLBOX_ROOT"] = str(paths.APP_ROOT)
        env["TOOLBOX_RUNTIME"] = str(paths.RUNTIME_DIR)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        # Toolbox policy: silence Python-level warnings (pkg_resources
        # deprecation noise and friends) so console windows show only the
        # tool's own output.  Applies to every child, incl. bat-wrapped
        # python invocations.
        env["PYTHONWARNINGS"] = "ignore"
        env.pop("PYTHONPATH", None)
        if kind == "python":
            p = self.python_path()
            if p:
                home = p.parent
                env["PYTHONHOME"] = str(home)
                scripts = home / "Scripts"
                parts = [str(home)]
                if scripts.is_dir():
                    parts.append(str(scripts))
                env["PATH"] = os.pathsep.join(parts + [env.get("PATH", "")])
        elif kind == "java" and java_version:
            home = self.java_home(java_version)
            if home:
                env["JAVA_HOME"] = str(home)
                env["PATH"] = os.pathsep.join([str(home / "bin"), env.get("PATH", "")])
                env.pop("CLASSPATH", None)
        return env


runtime = RuntimeManager()
