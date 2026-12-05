from __future__ import annotations

import ctypes
import logging
import os
import threading
from ctypes import wintypes
from typing import Any, Callable

from . import config, paths

log = logging.getLogger(__name__)

IS_WINDOWS = os.name == "nt"

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_RELOAD = WM_APP + 2
WM_STOP = WM_APP + 3
WM_HOTKEY = 0x0312
WM_COMMAND = 0x0111

NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
IDI_APPLICATION = 32512

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080

HOTKEY_ID = 0x5A53  # "ZS"

_VK = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
       "backspace": 0x08, "delete": 0x2E, "insert": 0x2D, "home": 0x24,
       "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "up": 0x26,
       "down": 0x28, "left": 0x25, "right": 0x27, "`": 0xC0, "-": 0xBD,
       "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC, ";": 0xBA, "'": 0xDE,
       ",": 0xBC, ".": 0xBE, "/": 0xBF}
for _i in range(1, 25):
    _VK[f"f{_i}"] = 0x70 + _i - 1
for _c in "abcdefghijklmnopqrstuvwxyz":
    _VK[_c] = ord(_c.upper())
for _c in "0123456789":
    _VK[_c] = ord(_c)

_MODS = {
    "ctrl": MOD_CONTROL, "control": MOD_CONTROL, "ctl": MOD_CONTROL,
    "alt": MOD_ALT, "shift": MOD_SHIFT,
    "win": MOD_WIN, "cmd": MOD_WIN, "meta": MOD_WIN, "super": MOD_WIN,
}
_MOD_LABELS = [(MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"), (MOD_SHIFT, "Shift"), (MOD_WIN, "Win")]


def format_hotkey(combo: str) -> str:
    parsed = parse_hotkey(combo)
    if not parsed:
        return str(combo or "")
    mods, key = parsed
    labels = [label for bit, label in _MOD_LABELS if mods & bit]
    labels.append(key.upper() if len(key) == 1 else key.title())
    return "+".join(labels)


def parse_hotkey(combo: str) -> tuple[int, str] | None:
    text = str(combo or "").strip()
    if not text:
        return None
    parts = [p.strip().lower() for p in text.replace(" ", "").split("+") if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    key = ""
    for part in parts:
        if part in _MODS:
            mods |= _MODS[part]
        else:
            if key:
                return None
            key = part
    if not key or not mods or key not in _VK:
        return None
    return mods, key


if IS_WINDOWS:
    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                 wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", wintypes.BYTE * 8),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    # Use the stdlib wintypes.MSG: winutil.py also configures the shared
    # ctypes.windll.user32 function signatures with POINTER(wintypes.MSG).
    # Defining a second, structurally identical MSG class here caused
    # "expected LP_MSG instance instead of pointer to MSG" at GetMessageW and
    # killed the hotkey/tray message loop on real Windows sessions.
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32

    # Explicit signatures matter on 64-bit Windows: ctypes defaults to a
    # 32-bit int return value, which truncates HWND/HICON/HMENU handles.
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.LoadIconW.restype = wintypes.HICON
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT,
                                   ctypes.c_size_t, wintypes.LPCWSTR]
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      wintypes.HWND, ctypes.c_void_p]
    user32.TrackPopupMenu.restype = ctypes.c_uint
    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                    wintypes.WPARAM, wintypes.LPARAM]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int,
                                      wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                   wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = ctypes.c_int
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT,
                                      wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD,
                                          ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL


class HotkeyService:
    """Windows global hotkey + optional tray icon.

    Runs a private message-only-ish window on a daemon thread.  All public
    methods are safe on macOS/Linux: they report `supported: false` instead of
    importing Win32 APIs.
    """

    def __init__(self, on_action: Callable[[str], None], title: str = "") -> None:
        self.on_action = on_action
        self.title = title or paths.APP_NAME
        # The hidden message window must NOT reuse the app window title:
        # FindWindowW(None, APP_TITLE) would otherwise return this invisible
        # window, making every "is the toolbox window open?" check succeed and
        # sending WM_CLOSE to the wrong window.
        self.window_title = f"{self.title} · HotkeyHost"
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._lock = threading.RLock()
        self._hwnd = 0
        self._class_name = f"ZHSSHotkey_{os.getpid()}"
        self._wndproc = None
        self._wndclass = None
        self._icon = 0
        self._icon_owned = False
        self._tray_added = False
        self._taskbar_msg = 0
        self._status: dict[str, Any] = {
            "supported": IS_WINDOWS,
            "enabled": False,
            "registered": False,
            "tray": False,
            "combo": "",
            "error": "" if IS_WINDOWS else "仅 Windows 支持全局快捷键",
            "tray_error": "",
        }
        self._icon_path = paths.WEB_DIR / "assets" / "icon.ico"

    # ---------- public ----------
    def status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._status)

    def start(self) -> dict[str, Any]:
        if not IS_WINDOWS:
            return self.status()
        with self._lock:
            if self._thread and self._thread.is_alive():
                return self.status()
            self._ready.clear()
            self._thread = threading.Thread(target=self._run, name="zhss-hotkey", daemon=True)
            self._thread.start()
        self._ready.wait(2.0)
        return self.status()

    def reload(self) -> dict[str, Any]:
        if not IS_WINDOWS:
            return self.status()
        hwnd = self._hwnd
        if hwnd:
            user32.PostMessageW(hwnd, WM_RELOAD, 0, 0)
        return self.status()

    def stop(self) -> None:
        if not IS_WINDOWS:
            return
        hwnd = self._hwnd
        if hwnd:
            user32.PostMessageW(hwnd, WM_STOP, 0, 0)
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(2.0)
        with self._lock:
            self._thread = None
            self._hwnd = 0

    # ---------- thread ----------
    def _settings(self) -> tuple[bool, str, bool]:
        app = config.load_settings().get("app") or {}
        enabled = bool(app.get("hotkey_enabled", True))
        combo = str(app.get("hotkey") or "Ctrl+Alt+Q")
        tray = bool(app.get("tray_resident", True))
        return enabled, combo, tray

    def _run(self) -> None:
        try:
            hinstance = kernel32.GetModuleHandleW(None)
            self._wndproc = WNDPROC(self._wnd_proc)
            wc = WNDCLASSW()
            wc.style = 0
            wc.lpfnWndProc = self._wndproc
            wc.cbClsExtra = 0
            wc.cbWndExtra = 0
            wc.hInstance = hinstance
            wc.hIcon = 0
            wc.hCursor = 0
            wc.hbrBackground = 0
            wc.lpszMenuName = None
            wc.lpszClassName = self._class_name
            if not user32.RegisterClassW(ctypes.byref(wc)):
                err = ctypes.get_last_error()
                # Class may already exist from a previous failed start; continue.
                if not user32.FindWindowW(self._class_name, None):
                    raise OSError(f"RegisterClassW failed ({err})")
            self._wndclass = wc
            hwnd = user32.CreateWindowExW(
                0, self._class_name, self.window_title, 0, 0, 0, 0, 0,
                None, None, hinstance, None)
            if not hwnd:
                raise OSError("CreateWindowExW failed")
            self._hwnd = hwnd
            try:
                self._taskbar_msg = int(user32.RegisterWindowMessageW("TaskbarCreated"))
            except Exception:
                self._taskbar_msg = 0
            self._apply(initial=True)
            msg = wintypes.MSG()
            while True:
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret in (0, -1):
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            log.exception("hotkey service failed")
            with self._lock:
                self._status.update({"registered": False, "tray": False, "error": str(exc)[:200]})
        finally:
            self._cleanup()
            self._ready.set()
            with self._lock:
                self._status.update({"registered": False, "tray": False})
            log.info("hotkey service stopped")

    def _apply(self, initial: bool = False) -> None:
        enabled, combo, tray = self._settings()
        with self._lock:
            self._status.update({
                "enabled": enabled,
                "combo": format_hotkey(combo),
                "error": "",
                "tray_error": "",
            })
        hwnd = self._hwnd
        if not hwnd:
            self._ready.set()
            return
        user32.UnregisterHotKey(hwnd, HOTKEY_ID)
        registered = False
        if enabled:
            parsed = parse_hotkey(combo)
            if not parsed:
                with self._lock:
                    self._status.update({"registered": False, "error": "快捷键格式无效"})
            else:
                mods, key = parsed
                vk = _VK[key]
                if user32.RegisterHotKey(hwnd, HOTKEY_ID, mods | MOD_NOREPEAT, vk):
                    registered = True
                else:
                    err = 0
                    try:
                        err = int(kernel32.GetLastError() or 0)
                    except Exception:
                        pass
                    with self._lock:
                        self._status.update({
                            "registered": False,
                            "error": ("快捷键注册失败" +
                                      (f"（Windows 错误 {err}）" if err else "") +
                                      "；可能被其他程序占用"),
                        })
        with self._lock:
            self._status["registered"] = registered
        if tray:
            self._tray_add()
        else:
            self._tray_remove()
        if initial:
            self._ready.set()

    def _load_icon(self) -> int:
        if self._icon:
            return self._icon
        icon = 0
        try:
            icon = int(user32.LoadImageW(
                None, str(self._icon_path), IMAGE_ICON, 0, 0,
                LR_LOADFROMFILE | LR_DEFAULTSIZE) or 0)
            self._icon_owned = bool(icon)
        except Exception:
            icon = 0
        if not icon:
            icon = int(user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION)) or 0)
            self._icon_owned = False
        self._icon = icon
        return icon

    def _tray_data(self) -> "NOTIFYICONDATAW":
        data = NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        data.hWnd = self._hwnd
        data.uID = 1
        data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        data.uCallbackMessage = WM_TRAY
        data.hIcon = self._load_icon()
        tip = f"{self.title} · {self._status.get('combo') or '快捷键'} 呼出"
        data.szTip = tip[:127]
        return data

    def _tray_add(self) -> None:
        with self._lock:
            if self._tray_added:
                return
        try:
            data = self._tray_data()
            ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(data)))
            if ok:
                with self._lock:
                    self._tray_added = True
                    self._status["tray"] = True
                    self._status["tray_error"] = ""
            else:
                with self._lock:
                    self._status.update({
                        "tray": False,
                        "tray_error": "托盘图标添加失败（当前会话可能没有桌面）",
                    })
        except Exception as exc:
            log.warning("tray add failed: %s", exc)
            with self._lock:
                self._status.update({
                    "tray": False,
                    "tray_error": "托盘图标添加失败（当前会话可能没有桌面）",
                })

    def _tray_remove(self) -> None:
        with self._lock:
            if not self._tray_added:
                self._status["tray"] = False
                return
        try:
            data = self._tray_data()
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(data))
        except Exception:
            pass
        with self._lock:
            self._tray_added = False
            self._status["tray"] = False

    def _show_menu(self) -> None:
        try:
            menu = user32.CreatePopupMenu()
            if not menu:
                return
            user32.AppendMenuW(menu, MF_STRING, 1, "打开工具箱")
            user32.AppendMenuW(menu, MF_STRING, 2, "快捷工具")
            user32.AppendMenuW(menu, MF_STRING, 3, "使用记录")
            user32.AppendMenuW(menu, MF_STRING, 4, "设置")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, 5, "退出工具箱")
            pt = POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(self._hwnd)
            cmd = user32.TrackPopupMenu(
                menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
                pt.x, pt.y, 0, self._hwnd, None)
            user32.PostMessageW(self._hwnd, 0, 0, 0)
            user32.DestroyMenu(menu)
            if cmd == 1:
                self._action("open")
            elif cmd == 2:
                self._action("quick")
            elif cmd == 3:
                self._action("usage")
            elif cmd == 4:
                self._action("settings")
            elif cmd == 5:
                self._action("quit")
        except Exception:
            log.exception("tray menu failed")

    def _action(self, action: str) -> None:
        try:
            threading.Thread(target=self.on_action, args=(action,), daemon=True).start()
        except Exception:
            log.exception("hotkey action dispatch failed")

    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_HOTKEY:
                self._action("open")
                return 0
            if msg == WM_TRAY:
                event = int(lparam) & 0xFFFF
                if event in (0x0202, 0x0203):  # WM_LBUTTONUP / WM_LBUTTONDBLCLK
                    self._action("open")
                elif event == 0x0205:  # WM_RBUTTONUP
                    self._show_menu()
                return 0
            if msg == WM_COMMAND:
                return 0
            if self._taskbar_msg and msg == self._taskbar_msg:
                # Explorer restarted (logon/explorer crash): the old tray icon
                # is gone.  Re-add it so a hidden-to-tray app never becomes
                # unreachable.
                with self._lock:
                    self._tray_added = False
                self._tray_add()
                return 0
            if msg == WM_RELOAD:
                self._apply()
                return 0
            if msg == WM_STOP:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == 0x0010:  # WM_CLOSE
                user32.DestroyWindow(hwnd)
                return 0
            if msg == 0x0002:  # WM_DESTROY
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            log.exception("hotkey wndproc failed")
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _cleanup(self) -> None:
        hwnd = self._hwnd
        try:
            if hwnd:
                user32.UnregisterHotKey(hwnd, HOTKEY_ID)
        except Exception:
            pass
        self._tray_remove()
        try:
            if self._icon_owned and self._icon:
                user32.DestroyIcon(self._icon)
        except Exception:
            pass
        self._icon = 0
        try:
            if hwnd:
                user32.DestroyWindow(hwnd)
        except Exception:
            pass
        self._hwnd = 0
        try:
            if self._wndclass is not None:
                user32.UnregisterClassW(self._class_name, self._wndclass.hInstance)
        except Exception:
            pass
