from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from core import config, hotkey, models, paths, processes, usage, winutil
from core.api import Api, ApiContext, ApiError

log = logging.getLogger("zhss.app")

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".txt": "text/plain; charset=utf-8",
}


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, handler):
        super().__init__(addr, handler)
        self.api: Api | None = None
        self.dev = False


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ZHSS-Toolbox/1.5"

    def log_message(self, fmt, *args):  # noqa: A003
        log.debug("HTTP " + fmt, *args)

    # ---------- response helpers ----------
    def _send(self, status: int, data: bytes, content_type: str, headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        # Basic hardening for the local-only server.
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if content_type.startswith("text/html"):
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                             "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                             "connect-src 'self'; font-src 'self'")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # The browser can abort a request while reloading or closing a tab.
            # This is normal and must not produce an error traceback.
            pass

    def _json(self, status: int, payload: dict, headers: dict[str, str] | None = None) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, data, "application/json; charset=utf-8", headers)

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"ok": False, "error": message})

    # ---------- request helpers ----------
    def _host_ok(self) -> bool:
        """Reject DNS-rebinding requests whose Host is not this local server."""
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return True  # browsers always send Host; only legacy tools omit it
        port = self.server.server_address[1]
        return host in {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}

    # NOTE: no session token by design.  The server is bound to 127.0.0.1 and
    # every request is validated against the Host allowlist above (which kills
    # DNS-rebinding), while per-port cookies cannot be shared across multiple
    # toolbox instances — a token there caused "会话已失效" whenever two
    # distributions ran side by side.

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > 4 * 1024 * 1024:
            raise ApiError("请求体过大", 413)
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except Exception:
            raise ApiError("请求 JSON 格式不正确")
        return data if isinstance(data, dict) else {}

    def _handle(self, method: str) -> None:
        if not self._host_ok():
            self._error(403, "拒绝访问：Host 不正确")
            return
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        query = {k: v[-1] if v else "" for k, v in parse_qs(parsed.query).items()}
        if path.startswith("/api/"):
            try:
                body = self._body() if method in {"POST", "PUT"} else {}
                server: AppServer = self.server  # type: ignore[assignment]
                payload = server.api.handle(method, path, query, body)  # type: ignore[union-attr]
                self._json(200, payload)
            except ApiError as exc:
                self._error(exc.status, exc.message)
            except Exception as exc:
                log.exception("unhandled api error")
                self._error(500, f"服务异常：{exc}")
            return
        if method != "GET":
            self._error(405, "不支持的请求方法")
            return
        self._serve_static(path)

    def _serve_static(self, path: str) -> None:
        rel = path.lstrip("/")
        if not rel:
            rel = "index.html"
        base = paths.WEB_DIR.resolve()
        try:
            target = (base / rel).resolve()
            target.relative_to(base)
        except (ValueError, OSError):
            self._error(404, "文件不存在")
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            self._error(404, "文件不存在")
            return
        try:
            data = target.read_bytes()
        except OSError:
            self._error(404, "文件不存在")
            return
        self._send(200, data, MIME.get(target.suffix.lower(), "application/octet-stream"))

    def do_GET(self):  # noqa: N802
        self._handle("GET")

    def do_POST(self):  # noqa: N802
        self._handle("POST")

    def do_PUT(self):  # noqa: N802
        self._handle("PUT")

    def do_DELETE(self):  # noqa: N802
        self._handle("DELETE")


def _profile_suffix(theme: str) -> str:
    value = str(theme or "system").strip().lower()
    return value if value in {"light", "dark"} else "system"


def _browser_profile_path(browser: Path, theme: str = "system") -> Path:
    prefix = winutil.browser_profile_prefix(browser)
    profile_root = Path(os.environ.get("LOCALAPPDATA", str(paths.DATA_DIR))) / "ZHSS-Toolbox"
    profile_root.mkdir(parents=True, exist_ok=True)
    profile = profile_root / f"{prefix}-{_profile_suffix(theme)}"
    profile.mkdir(parents=True, exist_ok=True)
    return profile


def _prepare_browser_profile(browser: Path, theme: str = "system") -> Path:
    prefix = winutil.browser_profile_prefix(browser)
    profile_root = Path(os.environ.get("LOCALAPPDATA", str(paths.DATA_DIR))) / "ZHSS-Toolbox"
    profile_root.mkdir(parents=True, exist_ok=True)
    # Keep one stable profile per theme mode so each mode keeps its state.
    keep = {f"{prefix}-system", f"{prefix}-light", f"{prefix}-dark"}
    for old in profile_root.glob(f"{prefix}-*"):
        if old.name not in keep:
            shutil.rmtree(old, ignore_errors=True)
    profile = _browser_profile_path(browser, theme)
    # Reset only the persisted window placement.  Previously this deleted the
    # whole Preferences/Local State files, which also wiped Edge's first-run
    # markers — Edge 157+ then re-showed its "default browser welcome"
    # campaign page next to the toolbox window on every launch.
    for prefs in (profile / "Preferences", profile / "Default" / "Preferences"):
        try:
            data = json.loads(prefs.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                changed = False
                if "window_placement" in data:
                    data.pop("window_placement")
                    changed = True
                browser_cfg = data.get("browser")
                if isinstance(browser_cfg, dict) and "window_placement" in browser_cfg:
                    browser_cfg.pop("window_placement")
                    changed = True
                if changed:
                    prefs.write_text(json.dumps(data), encoding="utf-8")
        except Exception:
            pass
    for sessions in (profile / "Sessions", profile / "Default" / "Sessions"):
        shutil.rmtree(sessions, ignore_errors=True)
    return profile


def launch_app_window(url: str, reset_profile: bool = True,
                      browser: Path | None = None) -> subprocess.Popen | None:
    """Open a chromeless app window; Edge first, else another Chromium browser."""
    browser = browser or winutil.app_window_executable()
    if not browser:
        return None
    settings = config.load_settings()
    app_settings = settings.get("app") or {}
    theme = str(app_settings.get("theme") or "system").strip().lower()
    disable_gpu = (not bool(app_settings.get("hardware_acceleration", True))
                   or os.environ.get("ZHSS_DISABLE_GPU") == "1")
    # When adopting an existing server, the browser may still be running with
    # this profile; do not delete its state files out from under it.
    profile = (_prepare_browser_profile(browser, theme) if reset_profile
               else _browser_profile_path(browser, theme))
    win_w, win_h, win_x, win_y = default_window_geometry()
    log.info("app window via %s, geometry %sx%s at %s,%s",
             browser.name, win_w, win_h, win_x, win_y)
    light = winutil.theme_is_light(theme)
    args = [
        str(browser),
        f"--app={url}",
        f"--window-size={win_w},{win_h}",
        f"--window-position={win_x},{win_y}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if disable_gpu:
        # Recovery switch for GPU-driver black screens / colour corruption in
        # the Chromium app window (settings → 兼容性, or --safe-mode).
        args.append("--disable-gpu")
    args += [
        # Force the real Windows frame: Chromium's custom app-window titlebar
        # ignores DWM caption colours, while the native frame honours them.
        "--disable-features=msEdgeSidebarV2,Windows10CustomTitlebar,Windows11CustomTitlebar,msEdgeCustomTitleBar,msEdgeCustomTitlebar",
        f"--default-background-color={'F8F9FC' if light else '0F131A'}",
        # Deliberately NO --force-light/dark-mode: those flags pin the whole
        # browser process's prefers-color-scheme, which breaks the page's
        # system-theme sync after switching back to "跟随系统".  The page
        # drives its own palette (meta color-scheme) and the title bar is
        # painted via DWM; browser internal widgets follow color-scheme too.
    ]
    return subprocess.Popen(args)


def existing_instance() -> bool:
    f = paths.DATA_DIR / "instance.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        port = int(data.get("port") or 0)
    except Exception:
        return False
    if not port:
        return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1.5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if not (payload.get("ok") and payload.get("app") == paths.APP_NAME):
            return False
        if winutil.focus_window(paths.APP_TITLE):
            print(f"{paths.APP_NAME} 已在运行：http://127.0.0.1:{port}/")
            return True
        # The server survived but its window is gone (e.g. the browser was
        # closed).  Reuse that server instead of starting a second instance.
        log.info("existing server without a window; reopening %s", port)
        browser = winutil.app_window_executable()
        try:
            # A zombie profile browser (forced close / foreign-session launch)
            # swallows new --app launches silently; clear it and retry.
            if browser:
                winutil.kill_profile_browser(browser.name)
            if launch_app_window(f"http://127.0.0.1:{port}/?summon=1", reset_profile=False,
                                 browser=browser) is not None:
                return True
        except Exception:
            log.exception("failed to reopen existing instance window")
        log.warning("reopening the app window failed; falling back to default browser")
        webbrowser.open(f"http://127.0.0.1:{port}/")
        return True
    except Exception:
        return False


def default_window_geometry() -> tuple[int, int, int, int]:
    """Return a screen-relative window size/position in DIPs."""
    if os.name != "nt":
        return 800, 550, 410, 160
    try:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        user32 = ctypes.windll.user32
        width = int(user32.GetSystemMetrics(0))
        height = int(user32.GetSystemMetrics(1))
        try:
            dpi = int(user32.GetDpiForSystem())
        except Exception:
            dpi = 96
        scale = (dpi / 96.0) if dpi else 1.0
        lw = width / scale
        lh = height / scale
        w = max(760, min(1100, int(lw * 0.685)))
        h = max(520, min(760, int(lh * 0.714)))
        x = max(0, int((lw - w) / 2))
        y = max(0, int((lh - h) / 2))
        return int(w), int(h), int(x), int(y)
    except Exception:
        return 800, 550, 410, 160


class ToolboxApp:
    def __init__(self, dev: bool = False, port: int = 0, demo: bool = False,
                 safe_mode: bool = False) -> None:
        self.dev = dev
        self.demo = demo
        self.safe_mode = safe_mode
        self.ctx = ApiContext(dev, demo, self.shutdown)
        self.api = Api(self.ctx)
        self.server = AppServer(("127.0.0.1", port), Handler)
        self.server.api = self.api
        self.server.dev = dev
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/"
        self._stopping = False
        self._edge_retry_done = False
        self._browser_proc: subprocess.Popen | None = None
        self._browser_exe: Path | None = None
        self._native_proc: subprocess.Popen | None = None
        self._window_lock = threading.RLock()
        self._window = None
        self._close_guard = None
        self._resident_prompted = False
        self._tray_dialog = False
        self.hotkey = hotkey.HotkeyService(self._on_hotkey_action, title=paths.APP_TITLE)
        self.ctx.hotkey = self.hotkey
        self.ctx.prepare_restart = self._stop_native_helper

    # ---------- global summon / tray ----------
    def _resident_enabled(self) -> bool:
        if self.dev or self.safe_mode:
            return False
        app = config.load_settings().get("app") or {}
        if not bool(app.get("tray_resident", True)):
            return False
        # Never hide into an invisible "tray" if the icon could not be added
        # (Explorer not running, security software blocking Shell_NotifyIcon,
        # or the service failed to start).  In that case closing must exit.
        try:
            return bool(self.hotkey.status().get("tray"))
        except Exception:
            return False

    def _on_hotkey_action(self, action: str) -> None:
        try:
            if action == "quit":
                self._tray_quit()
            elif action == "settings":
                self.summon("settings")
            elif action == "quick":
                self.summon("quick")
            elif action == "usage":
                self.summon("usage")
            else:
                self.summon("palette")
        except Exception:
            log.exception("hotkey action failed: %s", action)

    def summon(self, mode: str = "palette") -> None:
        """Bring the window forward and ask the page to open a panel."""
        if self.safe_mode:
            return
        usage.record("hotkey", "global", mode)
        if winutil.focus_window(paths.APP_TITLE):
            self.ctx.trigger_summon(mode)
            return
        self.ctx.summon_event.clear()
        url = self.url + "?summon=1"
        if mode == "settings":
            url += "&modal=settings"
        elif mode == "quick":
            url += "&quick=codec"
        elif mode == "usage":
            url += "&usage=1"
        self.open_app_window(reset_profile=False, url=url)

    def _tray_quit(self) -> None:
        if self._tray_dialog:
            return
        self._tray_dialog = True
        try:
            running = processes.registry.list()
            # Do NOT set ctx.quitting here: _wait_for_browser returns when it
            # sees that flag, and if the user cancels this prompt the main
            # thread would already have left its window-watch loop (process
            # can exit and leave a dead Edge window behind).  shutdown() is
            # the only path that sets the real stopping state.
            if running:
                names: list[str] = []
                seen: set[str] = set()
                for p in running:
                    key = str(p.get("tool_id") or p.get("name") or "")
                    if key in seen:
                        continue
                    seen.add(key)
                    names.append(str(p.get("name") or "工具"))
                dark = not winutil.theme_is_light(
                    str((config.load_settings().get("app") or {}).get("theme") or "system").lower()
                )
                choice = winutil.confirm_close_tools(names, dark=dark)
                log.info("tray quit prompt choice=%s with %d running tool(s)", choice, len(names))
                if choice == 6:
                    for tid in {p.get("tool_id") for p in running if p.get("tool_id")}:
                        try:
                            processes.registry.stop_tool(str(tid))
                        except Exception:
                            log.exception("failed to stop tool %s", tid)
                elif choice not in (6, 7):
                    return
            self.shutdown()
        finally:
            self._tray_dialog = False

    # ---------- instance ----------
    def _instance_file(self) -> Path:
        return paths.DATA_DIR / "instance.json"

    def _write_instance(self) -> None:
        paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._instance_file().write_text(json.dumps({
            "pid": os.getpid(),
            "port": self.port,
            "title": paths.APP_TITLE,
            "started_at": models.now_iso(),
        }, ensure_ascii=False), encoding="utf-8")

    def _remove_instance(self) -> None:
        try:
            data = json.loads(self._instance_file().read_text(encoding="utf-8"))
            if int(data.get("pid") or 0) == os.getpid():
                self._instance_file().unlink(missing_ok=True)
        except Exception:
            pass

    # ---------- lifecycle ----------
    def run(self) -> None:
        if not self.dev:
            self._write_instance()
            # Tools may still be running from the previous toolbox process;
            # adopt them so the running badges and stop buttons keep working.
            processes.registry.load_persisted()
            if bool((config.load_settings().get("app") or {}).get("close_guard", True)):
                guard = winutil.CloseGuard(
                    paths.APP_TITLE,
                    processes.registry.has_running_fast,
                    self.ctx.close_intent.set,
                    fallback_close=lambda hwnd=0: winutil.close_window_handle(hwnd),
                    # The page clears the event as soon as its long-poll picks
                    # the intent up; still-set after the timeout means dead page.
                    fallback_claimed=lambda: not self.ctx.close_intent.is_set(),
                )
                ok = guard.start()
                self._close_guard = guard
                log.info("close guard %s", "installed" if ok else "unavailable")
        thread = threading.Thread(target=self.server.serve_forever, name="zhss-http", daemon=True)
        thread.start()
        log.info("server listening on %s", self.url)
        usage.record("app_start", paths.VERSION, "dev" if self.dev else "normal")
        if self.dev:
            print(self.url)
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                self.shutdown()
            return
        if not self.safe_mode:
            status = self.hotkey.start()
            log.info("hotkey service: %s", status)
        self.open_shell()

    def _force_close_window(self) -> None:
        """Bounded last-resort close; never let PowerShell hold shutdown open."""
        try:
            if self.dev:
                return
            winutil.close_windows(paths.APP_TITLE)
            deadline = time.time() + 0.8
            while time.time() < deadline and winutil.window_exists(paths.APP_TITLE):
                time.sleep(0.1)
            if not winutil.window_exists(paths.APP_TITLE):
                return
            browser = self._browser_exe or winutil.app_window_executable()
            if not browser:
                return
            log.warning("toolbox window still present at shutdown; killing %s profile", browser.name)
            killer = threading.Thread(
                target=winutil.kill_profile_browser,
                args=(browser.name,),
                name="zhss-force-close",
                daemon=True,
            )
            killer.start()
            killer.join(2.5)
            if killer.is_alive():
                # Killing the browser can be slow (AV/WMI); exiting is more
                # important than waiting forever for the window process.
                log.warning("force-close still running after 2.5s; exiting anyway")
        except Exception:
            log.exception("failed to force-close the toolbox window")

    def shutdown(self) -> None:
        if self._stopping:
            return
        self._stopping = True
        log.info("shutdown requested")
        try:
            self.hotkey.stop()
        except Exception:
            log.exception("hotkey stop failed")
        # Detach Job Objects before exiting so "仅退出工具箱" really leaves the
        # tools running; a successful "一键关闭" has already killed them, and
        # any failed stop is exactly the case the UI warns will keep running.
        try:
            processes.registry.release_all_jobs()
        except Exception:
            log.exception("releasing tool job handles failed")
        # The page can already be gone (crash) or the title lookup can fail;
        # in that case os._exit() would leave a dead Edge window showing a
        # stopped local server.  _force_close_window is bounded so a slow
        # taskkill/PowerShell can never keep the app half-shut forever.
        # Stop the native helper first: its window then cannot be mistaken for
        # a stuck Edge window and force-killed through the browser profile.
        try:
            if self._native_proc is not None and self._native_proc.poll() is None:
                self._native_proc.kill()
                try:
                    self._native_proc.wait(timeout=1.5)
                except Exception:
                    pass
        except Exception:
            log.exception("native webview stop failed")
        self._force_close_window()
        try:
            self.server.shutdown()
        except Exception:
            pass
        try:
            self.server.server_close()
        except Exception:
            pass
        self._remove_instance()
        try:
            import webview  # type: ignore
            if webview.windows:
                webview.destroy_window()
        except Exception:
            pass
        log.info("shutdown")
        try:
            logging.shutdown()
        except Exception:
            pass
        os._exit(0)

    def _set_icon_later(self) -> None:
        time.sleep(0.9)
        winutil.set_window_icon(paths.APP_TITLE, paths.WEB_DIR / "assets" / "icon.ico")

    def _native_preferred(self) -> bool:
        if os.name != "nt" or self.safe_mode:
            return False
        app = config.load_settings().get("app") or {}
        if str(app.get("shell") or "auto").lower() != "auto":
            return False
        if not bool(app.get("hardware_acceleration", True)):
            return False
        return (paths.VENDOR_DIR / "webview").is_dir()

    def _stop_native_helper(self) -> None:
        """Reap the helper so a quick reopen cannot hit the WebView2 data lock."""
        proc, self._native_proc = self._native_proc, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.kill()
            try:
                proc.wait(timeout=2.0)
            except Exception:
                pass
        except Exception:
            log.exception("failed to stop native webview helper")

    def _window_present(self) -> bool:
        """True only for the window owned by the helper we launched."""
        proc = self._native_proc
        if proc is not None:
            if proc.poll() is not None:
                self._stop_native_helper()
                return False
            return winutil.window_owned_by(paths.APP_TITLE, proc.pid)
        return winutil.window_exists(paths.APP_TITLE)

    def _open_native_window(self, url: str, reset_profile: bool = True) -> bool:
        """Spawn the WebView2 helper; return False when it cannot show a window."""
        py = paths.PYTHON_DIR / "pythonw.exe"
        script = paths.APP_DIR / "shell_webview.py"
        if not py.is_file() or not script.is_file():
            return False
        app = config.load_settings().get("app") or {}
        theme = str(app.get("theme") or "system").lower()
        light = winutil.theme_is_light(theme)
        win_w, win_h, win_x, win_y = default_window_geometry()
        edition = "".join(ch for ch in paths.APP_EDITION if ch.isalnum()) or "full"
        base_storage = (Path(os.environ.get("LOCALAPPDATA", str(paths.DATA_DIR)))
                        / "ZHSS-Toolbox" / f"webview-{edition}-{_profile_suffix(theme)}")
        token = secrets.token_hex(12)
        native_url = url + ("&" if "?" in url else "?") + "native=1&wtoken=" + token
        for attempt in range(2):
            storage = base_storage
            if attempt:
                # A stale helper can hold the WebView2 user-data folder lock
                # even after its window disappeared.  A one-off folder keeps
                # the tray/hotkey reopen working instead of falling back to a
                # blank Edge window.
                storage = base_storage.with_name(
                    base_storage.name + "-r" + time.strftime("%H%M%S"))
                log.warning("retrying native window with fresh data folder %s", storage.name)
            args = [
                str(py), str(script), "--url", native_url, "--title", paths.APP_TITLE,
                "--width", str(win_w), "--height", str(win_h),
                "--x", str(win_x), "--y", str(win_y),
                "--background", "#F8F9FC" if light else "#0F131A",
                "--storage", str(storage),
                "--icon", str(paths.WEB_DIR / "assets" / "icon.ico"),
            ]
            # A previous helper may still be tearing down and holding the
            # WebView2 user-data folder; never start on top of that lock.
            self._stop_native_helper()
            try:
                # Fixed executable + argument list; never a shell string.
                self._native_proc = subprocess.Popen(
                    args, cwd=str(paths.APP_ROOT), shell=False, close_fds=True)
            except Exception:
                log.exception("native webview launch failed")
                return False
            proc = self._native_proc
            deadline = time.time() + (12.0 if attempt == 0 else 8.0)
            while time.time() < deadline:
                # Require the window to belong to THIS helper: an old
                # Edge/native window with the same title must not masquerade
                # as success.
                if winutil.window_owned_by(paths.APP_TITLE, proc.pid):
                    # A titled window can still be a blank WebView2 shell.
                    # Wait for the page handshake before declaring success.
                    ready_deadline = time.time() + 10.0
                    while time.time() < ready_deadline:
                        if self.ctx.window_ready_token == token:
                            log.info("native WebView2 window started")
                            return True
                        if proc.poll() is not None:
                            break
                        time.sleep(0.2)
                    log.warning("native window appeared but the page never loaded")
                    self._stop_native_helper()
                    break
                if proc.poll() is not None:
                    log.warning("native WebView2 helper exited before creating a window")
                    self._stop_native_helper()
                    break
                time.sleep(0.2)
            else:
                log.warning("native WebView2 helper timed out")
                self._stop_native_helper()
        log.warning("native window unavailable; falling back to app window")
        return False

    def open_shell(self) -> None:
        # open_app_window prefers the native WebView2 helper when shell=auto
        # and transparently falls back to the Edge/Chromium app window.
        self.open_app_window()
        self._wait_for_browser()
        # A page-initiated quit sets ctx.quitting and closes the window, which
        # ends the watch loop above.  Shut down here as well so the native
        # helper cannot outlive a fast interpreter exit.
        if self.ctx.quitting and not self._stopping:
            self.shutdown()

    def open_app_window(self, reset_profile: bool = True, url: str | None = None) -> None:
        # Hotkey, tray and close-dialog can all ask for a window at once; one
        # lock prevents two helpers fighting over the WebView2 data folder.
        with self._window_lock:
            self.ctx.frameless = False
            target = url or self.url
            # Never stack a second toolbox window (native or Edge) when one is
            # already open: focus it instead.  Stacked same-title windows are
            # what made "close" act on the wrong window.
            if not reset_profile and self._window_present() and winutil.focus_window(paths.APP_TITLE):
                log.info("reusing existing toolbox window")
                return
            if self._native_preferred() and self._open_native_window(target, reset_profile):
                return
            browser = winutil.app_window_executable()
            self._browser_exe = browser
            try:
                self._browser_proc = launch_app_window(url or self.url, reset_profile=reset_profile,
                                                       browser=browser)
            except Exception as exc:
                log.warning("app window launch failed: %s", exc)
                self._browser_proc = None
            if self._browser_proc is None:
                log.warning("no Chromium browser for an app window; falling back to default browser")
                webbrowser.open(self.url)
            else:
                log.info("app window started via %s", browser.name if browser else "browser")

    def _reopen_window(self) -> bool:
        """Bring the toolbox window back before asking about running tools."""
        try:
            self.open_app_window(reset_profile=False)
        except Exception:
            log.exception("failed to reopen toolbox window")
            return False
        deadline = time.time() + 4.0
        while time.time() < deadline:
            if self._window_present():
                return True
            time.sleep(0.2)
        return False

    def _wait_for_browser(self) -> None:
        log.info("waiting for browser window at %s", self.url)
        started = time.time()
        seen_window = False
        tray_idle_logged = False
        titlebar_applied = False
        titlebar_at = 0.0
        while not self._stopping:
            time.sleep(0.4)
            if self.ctx.quitting:
                return
            if self.ctx.reopening:
                # The theme switch is replacing the Edge window; do not treat
                # its temporary absence as the user closing the toolbox.
                started = time.time()
                seen_window = False
                titlebar_applied = False
                titlebar_at = 0.0
                continue
            # The Edge process may delegate to another msedge process, so the
            # Popen handle is not a reliable "window is open" signal.  Check
            # the actual window instead (and, for the native shell, require
            # that it belongs to the helper we launched); Chromium timer
            # throttling then cannot cause a false shutdown.
            if self._window_present():
                now = time.time()
                theme = str((config.load_settings().get("app") or {}).get("theme") or "system").lower()
                dark = not winutil.theme_is_light(theme)
                if not titlebar_applied:
                    # Edge inherits the Windows title-bar theme; align it with
                    # the toolbox's own light/dark setting.
                    winutil.set_titlebar_theme(paths.APP_TITLE, dark)
                    titlebar_applied = True
                    titlebar_at = now
                elif 1.5 < now - titlebar_at < 3.0:
                    # The browser may repaint the frame just after the first
                    # show; apply the caption colors once more.
                    winutil.set_titlebar_theme(paths.APP_TITLE, dark)
                    titlebar_at = now
                seen_window = True
                tray_idle_logged = False
                self._resident_prompted = False
                self.ctx.hide_requested = False
                continue
            if not seen_window and time.time() - started < 60:
                # The browser is still creating its first window.  If it has
                # been 35s with no window at all, a zombie profile process is
                # likely swallowing the --app launch: clear it once and retry.
                # 35s grace: a cold browser start (first launch after boot /
                # after an update) can legitimately take longer than 20s and
                # must not be mistaken for a zombie profile lock.
                if not self._edge_retry_done and time.time() - started > 35:
                    self._edge_retry_done = True
                    if self._browser_exe and winutil.kill_profile_browser(self._browser_exe.name):
                        log.info("cleared zombie browser process; retrying window launch")
                        self.open_app_window(reset_profile=False)
                        started = time.time()
                continue
            if self._stopping:
                return
            # Do NOT kill the helper here: a hotkey/tray reopen may be in the
            # middle of spawning a new one, and this watch loop would kill it
            # before its window appears.  The next _open_native_window() reaps
            # any stale helper under its own control before spawning.
            resident = self._resident_enabled()
            if resident and self.ctx.hide_requested:
                # The page asked to hide (tray mode); do not interpret it as a
                # quit and do not show the native fallback prompt.
                if not tray_idle_logged:
                    log.info("window hidden to tray; staying resident")
                    tray_idle_logged = True
                time.sleep(0.8)
                continue
            running = processes.registry.list()
            if running and resident and self._resident_prompted:
                time.sleep(0.2)
                continue
            if running:
                names: list[str] = []
                seen: set[str] = set()
                for p in running:
                    key = str(p.get("tool_id") or p.get("name") or "")
                    if key in seen:
                        continue
                    seen.add(key)
                    names.append(str(p.get("name") or "工具"))
                log.info("toolbox window closed with %d running tool(s)", len(names))
                # Bring the window back first: the prompt should be shown over
                # the toolbox, not after it has disappeared.
                reopened = self._reopen_window()
                dialog_dark = not winutil.theme_is_light(
                    str((config.load_settings().get("app") or {}).get("theme") or "system").lower()
                )
                choice = winutil.confirm_close_tools(names, dark=dialog_dark)
                log.info("native close prompt choice=%s with %d running tool(s)", choice, len(names))
                if choice == 6:  # Yes: close all tools and exit
                    for tid in {p.get("tool_id") for p in running if p.get("tool_id")}:
                        try:
                            processes.registry.stop_tool(str(tid))
                        except Exception:
                            log.exception("failed to stop tool %s", tid)
                    winutil.close_window(paths.APP_TITLE)
                    self.shutdown()
                    return
                if choice == 7:  # No: keep tools, close toolbox
                    winutil.close_window(paths.APP_TITLE)
                    if resident:
                        log.info("toolbox hidden to tray; %d tool(s) keep running", len(names))
                        self._resident_prompted = True
                        continue
                    self.shutdown()
                    return
                # Cancel: keep the reopened window and the running tools.
                if reopened:
                    log.info("close cancelled; keeping reopened toolbox window")
                    seen_window = True
                    titlebar_applied = False
                    titlebar_at = 0.0
                    started = time.time()
                else:
                    log.info("close cancelled; window reopen failed")
                    seen_window = False
                    started = time.time()
                continue
            if resident:
                if not tray_idle_logged:
                    log.info("toolbox window closed; staying resident in tray")
                    tray_idle_logged = True
                titlebar_applied = False
                titlebar_at = 0.0
                time.sleep(0.8)
                continue
            log.info("toolbox window closed; shutting down")
            self.shutdown()
            return


def setup_logging(dev: bool) -> None:
    paths.LOG_DIR.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if root.handlers:
        return
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(paths.LOG_DIR / "app.log", maxBytes=2 * 1024 * 1024,
                             backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if dev:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)


def seed_demo() -> None:
    tools = config.load_tools()
    if tools:
        return
    demo_tools = [
        ("fscan", "fscan", "tools/fscan/fscan.exe", "exe", "console", "内网综合扫描工具"),
        ("Burp Suite Pro", "Burp Suite Pro 2026.6", "tools/BurpSuite_Pro_V2026.6/burpsuite_pro.jar", "jar", "gui", "Web 渗透测试与抓包代理平台"),
        ("冰蝎", "冰蝎", "tools/Behinder/Behinder.jar", "jar", "gui", "动态二进制加密的 WebShell 管理工具"),
        ("中国蚁剑", "中国蚁剑", "tools/AntSword/AntSword-Loader-v4.0.3-win32-x64/AntSword.exe", "exe", "gui", "开源的跨平台 WebShell 管理工具"),
        ("Yakit", "Yakit", "tools/yakit/Yakit.exe", "exe", "gui", "Yak 语言驱动的安全测试平台"),
        ("dirsearch", "dirsearch", "tools/dirsearch/dirsearch.py", "py", "console", "目录扫描与 403 绕过工具"),
        ("sqlmap", "sqlmap", "tools/sqlmap/sqlmap.py", "py", "console", "SQL 注入检测与利用工具"),
        ("TscanPlus", "TscanPlus", "tools/tscanplus/TscanPlus_Win_Amd64.exe", "exe", "gui", "综合漏洞扫描工具"),
        ("Cobalt Strike 4.7", "Cobalt Strike 4.7", "tools/Cobalt_Strike_4.7/cobaltstrike-client.jar", "jar", "gui", "红队协作与后渗透平台（客户端）"),
        ("哥斯拉", "哥斯拉", "tools/Godzilla/godzilla.jar", "jar", "gui", "WebShell 管理工具"),
        ("FinalShell", "FinalShell", "tools/finalshell/finalshell.exe", "exe", "gui", "SSH / 服务器管理客户端"),
        ("Proxifier", "Proxifier", "tools/proxifire/Proxifier.exe", "exe", "gui", "强制代理与网络转发工具"),
    ]
    out = []
    for name, display, path, typ, mode, desc in demo_tools:
        tool = models.normalize_tool({
            "name": name, "type": typ, "path": path, "run_mode": mode,
            "runtime": "python" if typ == "py" else ("auto" if typ == "jar" else ""),
            "description": desc, "category": "", "favorite": name in {"fscan", "Burp Suite Pro"},
        })
        tool["id"] = models.normalize_tool(tool)["id"]
        out.append(tool)
    config.save_tools(out)
    config.save_categories([])
    items = {}
    for tool in out:
        items[tool["id"]] = models.normalize_tutorial({
            "summary": tool.get("description") or "",
            "content": (
                f"# {tool['name']}\n\n## 简介\n{tool.get('description') or ''}\n\n"
                "## 启动\n点击运行即可。\n\n## 常用命令\n\n```text\n# 示例命令\n```\n\n"
                "## 注意事项\n- 仅限授权环境使用。\n"
            ),
            "commands": [
                {"label": "示例参数", "command": "-h <target>", "note": "演示数据", "kind": "params", "source": "demo"},
                {"label": "示例命令", "command": "tool.exe -h <target>", "note": "演示数据", "kind": "full", "source": "demo"},
            ] if tool["type"] in {"py", "exe"} else [],
            "source": "demo",
        })
    config.save_tutorials(items)
    log.info("demo config seeded: %s tools", len(out))


def main() -> None:
    parser = argparse.ArgumentParser(description=paths.APP_TITLE)
    parser.add_argument("--dev", action="store_true", help="只启动本地 HTTP 服务，用于界面调试")
    parser.add_argument("--demo", action="store_true", help="使用演示工具数据（仅开发）")
    parser.add_argument("--port", type=int, default=0, help="本地端口，0 表示随机")
    parser.add_argument("--safe-mode", action="store_true",
                        help="兼容模式：禁用浏览器硬件加速、全局快捷键与托盘")
    parser.add_argument("--version", action="version", version=paths.VERSION)
    args = parser.parse_args()

    if args.safe_mode:
        os.environ["ZHSS_DISABLE_GPU"] = "1"
    config.ensure_config()
    setup_logging(args.dev)
    winutil.set_app_id()
    # Recreate the root 启动工具箱.lnk with LOCAL paths on every start, so the
    # icon/target stay correct after the toolbox folder is moved or the app is
    # delivered as an extracted migration archive.
    try:
        winutil.ensure_root_launcher()
    except Exception:
        log.exception("root launcher refresh failed")
    if args.demo:
        seed_demo()
    if not args.dev and existing_instance():
        return
    app = ToolboxApp(dev=args.dev, port=args.port, demo=args.demo, safe_mode=args.safe_mode)
    try:
        app.run()
    except Exception:
        log.exception("fatal")
        raise


if __name__ == "__main__":
    main()
