from __future__ import annotations

import ctypes
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

log = logging.getLogger("zhss.winutil")

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    from ctypes import windll
    user32 = windll.user32
    shell32 = windll.shell32
    comdlg32 = windll.comdlg32
    ole32 = windll.ole32
    user32.FindWindowW.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.SendMessageW.restype = wintypes.LPARAM
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    # (SHBrowseForFolderW removed — pick_folder now uses the modern IFileDialog)
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

    class _POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class _MSLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("pt", _POINT),
            ("mouseData", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_void_p),
        ]

    _HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = ctypes.c_void_p
    user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    user32.GetDpiForWindow.restype = wintypes.UINT
    user32.WindowFromPoint.argtypes = [_POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.IsZoomed.restype = wintypes.BOOL
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
else:
    user32 = None
    shell32 = None
    comdlg32 = None
    ole32 = None


class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("hInstance", wintypes.HINSTANCE),
        ("lpstrFilter", wintypes.LPCWSTR),
        ("lpstrCustomFilter", wintypes.LPWSTR),
        ("nMaxCustFilter", wintypes.DWORD),
        ("nFilterIndex", wintypes.DWORD),
        ("lpstrFile", wintypes.LPWSTR),
        ("nMaxFile", wintypes.DWORD),
        ("lpstrFileTitle", wintypes.LPWSTR),
        ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", wintypes.LPCWSTR),
        ("lpstrTitle", wintypes.LPCWSTR),
        ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD),
        ("nFileExtension", wintypes.WORD),
        ("lpstrDefExt", wintypes.LPCWSTR),
        ("lCustData", wintypes.LPARAM),
        ("lpfnHook", wintypes.LPVOID),
        ("lpTemplateName", wintypes.LPCWSTR),
        ("pvReserved", wintypes.LPVOID),
        ("dwReserved", wintypes.DWORD),
        ("FlagsEx", wintypes.DWORD),
    ]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]


_IID_IFileDialog = "{42F85136-DB7E-439C-85F1-E4075D135FC8}"
_IID_IShellItem = "{43826D1E-E718-42EE-BC55-A1E261C37BFE}"
_CLSID_FileOpenDialog = "{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}"


if IS_WINDOWS:
    comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(OPENFILENAMEW)]
    comdlg32.GetOpenFileNameW.restype = wintypes.BOOL
    comdlg32.GetSaveFileNameW.argtypes = [ctypes.POINTER(OPENFILENAMEW)]
    comdlg32.GetSaveFileNameW.restype = wintypes.BOOL
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole32.CoCreateInstance.restype = ctypes.c_long
    ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_ulong,
        ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CLSIDFromString.restype = ctypes.c_long
    ole32.CLSIDFromString.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
    shell32.SHCreateItemFromParsingName.argtypes = [
        ctypes.c_wchar_p, ctypes.c_void_p, ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]


def _guid(text: str) -> _GUID:
    g = _GUID()
    ole32.CLSIDFromString(text, ctypes.byref(g))
    return g


def _filters(spec: str | None) -> str:
    if not spec:
        return "所有文件\0*.*\0\0"
    parts = [p.strip() for p in spec.split("|")]
    out = []
    for i in range(0, len(parts) - 1, 2):
        label, pattern = parts[i], parts[i + 1]
        out.append(f"{label}\0{pattern}\0")
    out.append("所有文件\0*.*\0")
    out.append("\0")
    return "".join(out)


def pick_file(title: str = "选择文件", initial_dir: str = "", filter_spec: str = "") -> str | None:
    if not IS_WINDOWS:
        return None
    buf = ctypes.create_unicode_buffer(32768)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = None
    ofn.lpstrFilter = _filters(filter_spec)
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrTitle = title
    ofn.lpstrInitialDir = initial_dir or None
    ofn.Flags = 0x00080000 | 0x00001000 | 0x00000800 | 0x00000008  # EXPLORER | FILEMUSTEXIST | PATHMUSTEXIST | NOCHANGEDIR
    try:
        ok = comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
    except Exception:
        return None
    return buf.value or None


def save_file(title: str = "保存文件", default_name: str = "", initial_dir: str = "",
              filter_spec: str = "") -> str | None:
    if not IS_WINDOWS:
        return None
    buf = ctypes.create_unicode_buffer(default_name or "", 32768)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.lpstrFilter = _filters(filter_spec)
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrTitle = title
    ofn.lpstrInitialDir = initial_dir or None
    ofn.Flags = 0x00080000 | 0x00000008 | 0x00000002  # EXPLORER | NOCHANGEDIR | OVERWRITEPROMPT
    try:
        ok = comdlg32.GetSaveFileNameW(ctypes.byref(ofn))
    except Exception:
        return None
    return buf.value or None


def pick_folder(title: str = "选择文件夹", initial_dir: str = "") -> str | None:
    """Modern Vista+ folder picker: IFileDialog with FOS_PICKFOLDERS.

    Replaces the legacy SHBrowseForFolder tree dialog, which looked nothing
    like the Explorer-style file dialogs used elsewhere in the toolbox.
    All COM calls go through explicit WINFUNCTYPE prototypes — raw c_void_p
    instances are not callable on every CPython build.
    """
    if not IS_WINDOWS:
        return None

    CLSCTX_INPROC_SERVER = 0x1
    COINIT_APARTMENTTHREADED = 0x2
    FOS_PICKFOLDERS = 0x20
    FOS_FORCEFILESYSTEM = 0x40
    SIG_FILESYSTEM_PATH = 0x80058000

    # IFileDialog vtable slots: 3 Show, 9 SetOptions, 10 GetOptions,
    # 12 SetFolder, 16 SetTitle, 19 GetResult; IShellItem: 5 GetDisplayName,
    # 2 Release.  All methods take `this` as their first argument.
    hr_this = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
    hr_this_pulong = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p,
                                        ctypes.POINTER(ctypes.c_ulong))
    hr_this_ulong = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_ulong)
    hr_this_str = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p)
    hr_this_pvoid = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p,
                                       ctypes.POINTER(ctypes.c_void_p))
    hr_this_2pvoid = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)
    hr_this_ulong_pvoid = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p,
                                             ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p))

    def method(obj, index, proto):
        # obj points to the COM object; its first pointer is the vtable.
        # vtable[index] holds the function address.
        vtbl = ctypes.cast(
            ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p)).contents,
            ctypes.POINTER(ctypes.c_void_p),
        )
        addr = ctypes.cast(vtbl[index], ctypes.c_void_p).value
        return proto(addr or 0)

    hr_init = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    pfd = ctypes.c_void_p()
    result = None
    try:
        if ole32.CoCreateInstance(
                ctypes.byref(_guid(_CLSID_FileOpenDialog)), None, CLSCTX_INPROC_SERVER,
                ctypes.byref(_guid(_IID_IFileDialog)), ctypes.byref(pfd)) != 0 or not pfd:
            return None
        options = ctypes.c_ulong()
        if title:
            # SetTitle before SetOptions: calling it right after the option
            # swap occasionally returned E_FAIL on Win11.
            method(pfd, 16, hr_this_str)(pfd, title)
        if method(pfd, 10, hr_this_pulong)(pfd, ctypes.byref(options)) != 0:
            return None
        if method(pfd, 9, hr_this_ulong)(
                pfd, options.value | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM) != 0:
            return None
        if initial_dir:
            psi = ctypes.c_void_p()
            if shell32.SHCreateItemFromParsingName(
                    initial_dir, None, ctypes.byref(_guid(_IID_IShellItem)),
                    ctypes.byref(psi)) == 0 and psi:
                method(pfd, 12, hr_this_2pvoid)(pfd, psi)      # SetFolder
                method(psi, 2, hr_this)(psi)                   # Release IShellItem
        if method(pfd, 3, hr_this)(pfd, None) != 0:            # Show; !=0 = cancel/error
            return None
        ppsi = ctypes.c_void_p()
        if method(pfd, 19, hr_this_pvoid)(pfd, ctypes.byref(ppsi)) != 0 or not ppsi:
            return None
        buf = ctypes.c_void_p()
        if method(ppsi, 5, hr_this_ulong_pvoid)(ppsi, SIG_FILESYSTEM_PATH, ctypes.byref(buf)) == 0 and buf:
            result = ctypes.wstring_at(buf)
            ole32.CoTaskMemFree(buf)
        method(ppsi, 2, hr_this)(ppsi)                         # Release result item
        return result
    except Exception:
        return None
    finally:
        if pfd:
            try:
                method(pfd, 2, hr_this)(pfd)                   # Release dialog
            except Exception:
                pass
        if hr_init in (0, 1):                                  # S_OK / S_FALSE
            try:
                ole32.CoUninitialize()
            except Exception:
                pass


def system_uses_light() -> bool:
    """Return True when Windows apps are set to light mode."""
    if not IS_WINDOWS:
        return True
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return bool(int(value))
    except Exception:
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return bool(int(value))
        except Exception:
            return True


def theme_is_light(theme: str | None) -> bool:
    """Resolve light/dark/system to a concrete light boolean."""
    value = str(theme or "system").strip().lower()
    if value == "light":
        return True
    if value == "dark":
        return False
    return system_uses_light()


def set_titlebar_theme(title: str, dark: bool) -> bool:
    """Ask DWM to paint the native title bar dark or light.

    Edge app windows inherit the current Windows title-bar theme, which is why
    a light page could still get a black title bar.  In addition to the
    immersive-dark-mode flag, Windows 11 lets us set the caption/text/border
    colors explicitly; that survives Edge repainting the frame.
    """
    if not IS_WINDOWS:
        return False
    try:
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        dwmapi = ctypes.windll.dwmapi
        value = ctypes.c_int(1 if dark else 0)
        applied = False
        # 20 is the current attribute id; 19 is the pre-20H1 fallback.
        for attr in (20, 19):
            try:
                if dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                    applied = True
                    break
            except Exception:
                continue

        # COLORREF = 0x00BBGGRR.  Use the same --bg-2 surface as the HTML
        # topbar so the native title bar and the toolbox row read as one
        # continuous band instead of a darker black strip.
        if dark:
            caption, text = 0x001A130F, 0x00F4EDE9   # #0F131A / #E9EDF4
        else:
            caption, text = 0x00FCF9F8, 0x00271811   # #F8F9FC / #111827
        for attr, color in ((35, caption), (36, text)):
            try:
                c = ctypes.c_int(color)
                dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(c), ctypes.sizeof(c))
            except Exception:
                continue

        if applied:
            # Force a non-client repaint so the new frame color is visible.
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0037)
        return applied
    except Exception:
        return False


def close_window(title: str) -> bool:
    """Ask a top-level window to close without killing its process."""
    if not IS_WINDOWS:
        return False
    try:
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        return True
    except Exception:
        return False


def close_windows(title: str) -> int:
    """Ask every top-level window with `title` to close; return the count."""
    if not IS_WINDOWS:
        return 0
    hwnds: list[int] = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        try:
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if buf.value == title:
                    hwnds.append(int(hwnd))
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumProc(_cb), 0)
    for hwnd in hwnds:
        try:
            user32.PostMessageW(hwnd, 0x0112, 0xF060, 0)  # WM_SYSCOMMAND / SC_CLOSE
            user32.PostMessageW(hwnd, 0x0010, 0, 0)       # WM_CLOSE
        except Exception:
            pass
    return len(hwnds)


def close_window_handle(hwnd: int, force: bool = True) -> bool:
    """Close the exact window that was clicked, not the first same-title one.

    Chromium app windows sometimes ignore a posted WM_CLOSE (especially after
    a renderer crash), so SC_CLOSE is tried first and a stale window is then
    force-closed through its owning process.  This is the close-guard fallback
    for a page that never answered the close-intent poll.
    """
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        user32.PostMessageW(hwnd, 0x0112, 0xF060, 0)  # WM_SYSCOMMAND / SC_CLOSE
        time.sleep(0.6)
        if not user32.IsWindow(hwnd):
            return True
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        time.sleep(0.8)
        if not user32.IsWindow(hwnd) or not force:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            log.warning("close-guard fallback force-closing window pid=%s", pid.value)
            subprocess.run(
                ["taskkill", "/PID", str(pid.value), "/T", "/F"],
                capture_output=True, text=True, timeout=8,
                creationflags=0x08000000,
            )
        return not user32.IsWindow(hwnd)
    except Exception:
        log.exception("close_window_handle failed")
        return False


class CloseGuard:
    """Swallow a click on the native close button while tools are running.

    The page is then notified through /api/close-intent and shows its own
    three-choice quit dialog before the window can close.  This is a global
    low-level mouse hook, but it only reacts when the toolbox window is the
    foreground window and the pointer is inside its close-button area.
    """

    WM_LBUTTONDOWN = 0x0201
    WH_MOUSE_LL = 14

    def __init__(self, title: str, is_busy, on_block, fallback_close=None,
                 fallback_claimed=None, fallback_timeout: float = 6.0) -> None:
        self.title = title
        self.is_busy = is_busy
        self.on_block = on_block
        # The hook swallows the click and relies on the page's close-intent
        # long-poll to show the quit dialog.  If the page is dead (crashed
        # renderer), nothing would ever consume the intent and the window
        # could not be closed with the X at all.  `fallback_close` posts a
        # real WM_CLOSE after `fallback_timeout` seconds unless
        # `fallback_claimed` reports the page already picked the intent up.
        self.fallback_close = fallback_close
        self.fallback_claimed = fallback_claimed
        self.fallback_timeout = max(2.0, float(fallback_timeout))
        self._hook = None
        self._proc = None
        self._failed = False
        self._close_hwnd = 0
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if not IS_WINDOWS:
            return False
        try:
            self._proc = _HOOKPROC(self._callback)
            self._thread = threading.Thread(target=self._run, name="zhss-close-guard", daemon=True)
            self._thread.start()
            for _ in range(20):
                if self._hook or self._failed:
                    break
                time.sleep(0.05)
            return bool(self._hook)
        except Exception:
            log.exception("close guard start failed")
            return False

    def _run(self) -> None:
        try:
            self._hook = user32.SetWindowsHookExW(self.WH_MOUSE_LL, self._proc, None, 0)
            if not self._hook:
                self._failed = True
                log.warning("SetWindowsHookExW(WH_MOUSE_LL) failed")
                return
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            self._failed = True
            log.exception("close guard loop failed")

    def _is_close_click(self, pt) -> bool:
        try:
            hwnd = user32.FindWindowW(None, self.title)
            if not hwnd:
                return False
            # Remember the exact window under the click: several toolbox
            # windows can share the title (a native one plus an Edge fallback),
            # and FindWindowW may return the other one.
            self._close_hwnd = int(hwnd)
            # Do not require the toolbox to be foreground: clicking the X of a
            # visible-but-inactive window normally closes it in one click.
            # WindowFromPoint makes sure the click really targets this window,
            # not another window overlapping the same screen area.
            target = user32.WindowFromPoint(pt)
            if not target:
                return False
            if user32.GetAncestor(target, 2) != hwnd:  # GA_ROOT
                return False
            rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return False
            try:
                dpi = int(user32.GetDpiForWindow(hwnd)) or 96
            except Exception:
                dpi = 96
            scale = dpi / 96.0
            close_w = int(48 * scale)
            caption_h = int(44 * scale)
            return (
                rect.right - close_w <= pt.x <= rect.right
                and rect.top <= pt.y <= rect.top + caption_h
            )
        except Exception:
            return False

    def _callback(self, n_code, w_param, l_param):
        try:
            if n_code == 0 and w_param == self.WM_LBUTTONDOWN:
                info = ctypes.cast(l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                if self._is_close_click(info.pt):
                    try:
                        busy = bool(self.is_busy())
                    except Exception:
                        busy = False
                    try:
                        # Bring the window forward and let the page show its
                        # quit dialog.  Intercept even with no tools running,
                        # so every X click gets a confirmation.
                        user32.SetForegroundWindow(user32.FindWindowW(None, self.title))
                        self.on_block()
                        if self.fallback_close:
                            threading.Thread(target=self._fallback_watchdog, daemon=True).start()
                        log.info("close guard intercepted native close click (busy=%s)", busy)
                    except Exception:
                        log.exception("close guard callback failed")
                    # Swallow the click so the native window does not close.
                    return 1
        except Exception:
            pass
        return user32.CallNextHookEx(self._hook, n_code, w_param, l_param)

    def _fallback_watchdog(self) -> None:
        time.sleep(self.fallback_timeout)
        try:
            if self.fallback_claimed is not None and self.fallback_claimed():
                return  # the page consumed the intent and is showing its dialog
            log.warning("close intent unclaimed after %.0fs; closing clicked window", self.fallback_timeout)
            try:
                self.fallback_close(self._close_hwnd)
            except TypeError:
                # Backward-compatible callable without the hwnd argument.
                self.fallback_close()
        except Exception:
            log.exception("close fallback failed")


def set_app_id(app_id: str = "ZHSS.Toolbox") -> None:
    if not IS_WINDOWS:
        return
    try:
        shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def set_window_icon(title: str, icon_path: str | Path) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        LR_DEFAULTSIZE = 0x0040
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        hicon = user32.LoadImageW(None, str(icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if not hicon:
            return False
        user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon)
        user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon)
        return True
    except Exception:
        return False


def window_minimize(title: str) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        return True
    except Exception:
        return False


def window_toggle_maximize(title: str) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        if user32.IsZoomed(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        else:
            user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
        return True
    except Exception:
        return False


def start_window_drag(title: str) -> bool:
    """Start a native caption drag from an HTML title bar mousedown."""
    if not IS_WINDOWS:
        return False
    try:
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        user32.ReleaseCapture()
        user32.SendMessageW(hwnd, 0x00A1, 2, 0)  # WM_NCLBUTTONDOWN, HTCAPTION
        return True
    except Exception:
        return False


def window_exists(title: str) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(user32.FindWindowW(None, title))
    except Exception:
        return False


def focus_window(title: str) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        SW_RESTORE = 9
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def visible_windows() -> dict[int, str]:
    """Return {hwnd: title} for visible top-level windows."""
    if not IS_WINDOWS:
        return {}
    result: dict[int, str] = {}
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        try:
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    result[int(hwnd)] = buf.value
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumProc(_cb), 0)
    return result


def window_owned_by(title: str, pid: int) -> bool:
    """True when a top-level window with `title` belongs to process `pid`.

    The toolbox can briefly have several windows with the same title (native
    helper plus an Edge fallback).  Checking the owning PID prevents a stale
    window from being mistaken for the window we just launched.
    """
    if not IS_WINDOWS or not pid:
        return False
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found = {"value": False}

    def _cb(hwnd, _lparam):
        try:
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if buf.value == title:
                    owner = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                    if int(owner.value) == int(pid):
                        found["value"] = True
                        return False
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumProc(_cb), 0)
    return found["value"]


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("fMask", ctypes.c_ulong),
        ("hwnd", ctypes.c_void_p),
        ("lpVerb", ctypes.c_wchar_p),
        ("lpFile", ctypes.c_wchar_p),
        ("lpParameters", ctypes.c_wchar_p),
        ("lpDirectory", ctypes.c_wchar_p),
        ("nShow", ctypes.c_int),
        ("hInstApp", ctypes.c_void_p),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", ctypes.c_void_p),
        ("hkeyClass", ctypes.c_void_p),
        ("dwHotKey", ctypes.c_ulong),
        ("hIcon", ctypes.c_void_p),
        ("hProcess", ctypes.c_void_p),
    ]


if IS_WINDOWS:
    _shell32_runas = windll.shell32
    _shell32_runas.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
    _shell32_runas.ShellExecuteExW.restype = ctypes.c_int
    windll.kernel32.GetProcessId.argtypes = [ctypes.c_void_p]
    windll.kernel32.GetProcessId.restype = ctypes.c_ulong


def shell_execute_runas(file: str, params: str = "", cwd: str = "") -> int:
    """Start `file` elevated through the UAC prompt.

    Returns the new process id (0 when the shell does not report one).
    Raises RuntimeError when the user cancels the prompt or the launch fails.
    Shared by tool admin launches and elevated taskkill.
    """
    if not IS_WINDOWS:
        raise RuntimeError("管理员启动仅支持 Windows")
    info = _SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = file
    info.lpParameters = params or None
    info.lpDirectory = cwd or None
    info.nShow = 1
    try:
        ok = _shell32_runas.ShellExecuteExW(ctypes.byref(info))
    except Exception as exc:
        raise RuntimeError(f"管理员启动失败：{exc}")
    if not ok:
        err = int(windll.kernel32.GetLastError())
        if err == 1223:
            raise RuntimeError("已取消管理员授权")
        raise RuntimeError(f"管理员启动被取消或失败（code={err}）")
    pid = 0
    if info.hProcess:
        pid = int(windll.kernel32.GetProcessId(info.hProcess))
        windll.kernel32.CloseHandle(info.hProcess)
    return pid


# Chromium 内核浏览器（--app 支持因厂商而异；不支持时最多退回普通窗口）。
_CHROMIUM_EXE_NAMES = {
    "msedge.exe", "chrome.exe", "brave.exe", "brave-browser.exe",
    "chromium.exe", "vivaldi.exe", "opera.exe",
    "360se.exe", "360chrome.exe", "qqbrowser.exe", "sogouexplorer.exe",
    "liebao.exe", "maxthon.exe", "2345explorer.exe", "baidubrowser.exe",
    "ucbrowser.exe",
}


def _exe_from_command(command: str | None) -> Path | None:
    """从注册表 shell\\open\\command 里取出可执行文件路径。"""
    if not command:
        return None
    text = str(command).strip()
    if text.startswith('"'):
        end = text.find('"', 1)
        exe = text[1:end] if end > 0 else text.strip('"')
    else:
        exe = text.split(None, 1)[0]
    exe = os.path.expandvars(exe.strip())
    if not exe:
        return None
    path = Path(exe)
    if path.is_file():
        return path
    found = shutil.which(exe)
    return Path(found) if found else None


def _registry_value(root: int, subkey: str, name: str = "") -> str | None:
    if not IS_WINDOWS:
        return None
    try:
        import winreg
        with winreg.OpenKey(root, subkey) as key:
            value, _ = winreg.QueryValueEx(key, name)
        return str(value) if value else None
    except Exception:
        return None


def _app_paths_executable(exe_name: str) -> Path | None:
    """查 App Paths（HKLM/HKCU，含 WOW6432Node）定位浏览器。"""
    if not IS_WINDOWS:
        return None
    try:
        import winreg
        roots = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
        bases = (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths",
        )
        for root in roots:
            for base in bases:
                value = _registry_value(root, base + "\\" + exe_name, "")
                path = _exe_from_command(value)
                if path:
                    return path
    except Exception:
        pass
    found = shutil.which(exe_name)
    return Path(found) if found else None


def edge_executable() -> Path | None:
    """Locate Microsoft Edge, including per-user and non-standard installs."""
    if not IS_WINDOWS:
        return None
    candidates = [
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        # 32 位进程的 %ProgramFiles% 会被重定向，显式补上两个真实路径。
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    ]
    for path in candidates:
        if path.is_file():
            return path
    return _app_paths_executable("msedge.exe")


def default_browser_executable() -> Path | None:
    """Return the executable registered for http:// in the current user."""
    if not IS_WINDOWS:
        return None
    try:
        import winreg
        prog_id = _registry_value(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice",
            "ProgId",
        )
        if not prog_id:
            return None
        command = _registry_value(
            winreg.HKEY_CURRENT_USER,
            "Software\\Classes\\" + prog_id + "\\shell\\open\\command",
            "",
        )
        if not command:
            command = _registry_value(
                winreg.HKEY_CLASSES_ROOT,
                prog_id + "\\shell\\open\\command",
                "",
            )
        return _exe_from_command(command)
    except Exception:
        return None


def is_chromium_browser(path: Path | None) -> bool:
    return bool(path) and path.name.lower() in _CHROMIUM_EXE_NAMES


def _chromium_candidates() -> list[Path]:
    if not IS_WINDOWS:
        return []
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    roots = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
        Path(r"C:\Program Files"),
        Path(r"C:\Program Files (x86)"),
        local,
    ]
    rels = [
        ("Microsoft/Edge/Application/msedge.exe", roots),
        ("Google/Chrome/Application/chrome.exe", roots),
        ("BraveSoftware/Brave-Browser/Application/brave.exe", roots),
        ("Chromium/Application/chrome.exe", [local] + roots),
        ("Vivaldi/Application/vivaldi.exe", roots),
        ("Programs/Opera/opera.exe", [local] + roots),
    ]
    out: list[Path] = []
    seen: set[str] = set()
    for rel, bases in rels:
        for base in bases:
            path = base / rel
            key = str(path).lower()
            if key in seen:
                continue
            seen.add(key)
            if path.is_file():
                out.append(path)
    return out


def app_window_executable() -> Path | None:
    """Pick a Chromium browser able to open a chromeless --app window.

    Order: Edge first (existing look), then the user's default browser when it
    is Chromium-based, then any other known Chromium install.
    """
    if not IS_WINDOWS:
        return None
    edge = edge_executable()
    if edge:
        return edge
    default = default_browser_executable()
    if is_chromium_browser(default):
        return default
    for path in _chromium_candidates():
        if path.name.lower() != "msedge.exe":
            return path
    for name in ("chrome.exe", "brave.exe", "brave-browser.exe",
                 "vivaldi.exe", "opera.exe", "chromium.exe"):
        path = _app_paths_executable(name)
        if path:
            return path
    return None


def browser_profile_prefix(path: Path | None) -> str:
    """每个浏览器用独立的 user-data-dir，避免 Edge/Chrome 互相抢锁。"""
    name = path.name.lower() if path else ""
    if name == "msedge.exe":
        return "edge-profile"
    if name in {"chrome.exe", "chromium.exe"}:
        return "chrome-profile"
    if name in {"brave.exe", "brave-browser.exe"}:
        return "brave-profile"
    if name == "vivaldi.exe":
        return "vivaldi-profile"
    if name == "opera.exe":
        return "opera-profile"
    return "browser-profile"


def ensure_root_launcher() -> bool:
    """Recreate the 启动工具箱.lnk entry at the toolbox root with LOCAL paths.

    The lnk ships inside the migration archive with paths from the packing
    machine; rebuilding it on every app start keeps the icon and target
    correct after the folder is moved or re-extracted on another machine.
    While at it, create the desktop 智恒工具箱.lnk when it is missing: the
    migration SFX has no post-extract hook (stock 7-Zip SFX modules carry no
    installer config parser), so first app start is the moment the freshly
    extracted toolbox puts its shortcut on the desktop.
    """
    if not IS_WINDOWS:
        return False
    root = Path(__file__).resolve().parents[2]
    ps = (
        "$ws = New-Object -ComObject WScript.Shell;"
        "$lnk = $ws.CreateShortcut((Join-Path '" + str(root) + "' '启动工具箱.lnk'));"
        "$lnk.TargetPath = (Join-Path '" + str(root) + "' 'runtime\\python3\\pythonw.exe');"
        "$lnk.Arguments = 'App\\app.py';"
        "$lnk.WorkingDirectory = '" + str(root) + "';"
        "$lnk.IconLocation = (Join-Path '" + str(root) + "' 'App\\web\\assets\\icon-black.ico') + ',0';"
        "$lnk.Save();"
        "$safe = $ws.CreateShortcut((Join-Path '" + str(root) + "' '启动工具箱 - 兼容模式.lnk'));"
        "$safe.TargetPath = $lnk.TargetPath;"
        "$safe.Arguments = 'App\\app.py --safe-mode';"
        "$safe.WorkingDirectory = '" + str(root) + "';"
        "$safe.IconLocation = $lnk.IconLocation;"
        "$safe.Save();"
        "$desk = [Environment]::GetFolderPath('Desktop');"
        "$dpath = Join-Path $desk '智恒工具箱.lnk';"
        "if (-not (Test-Path $dpath)) {"
        "$d = $ws.CreateShortcut($dpath);"
        "$d.TargetPath = $lnk.TargetPath;"
        "$d.Arguments = $lnk.Arguments;"
        "$d.WorkingDirectory = '" + str(root) + "';"
        "$d.IconLocation = $lnk.IconLocation;"
        "$d.Save()"
        "}"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, timeout=30,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        return True
    except Exception:
        return False

def kill_profile_browser(exe_name: str = "msedge.exe") -> int:
    """Terminate leftover browser processes holding a toolbox app profile.

    A browser left behind by a forced close (or by a launch from another
    session) holds the profile's singleton without any visible window; new
    --app launches then hand off to that zombie and no window ever appears
    on the desktop.  Returns the number of processes killed.
    """
    if not IS_WINDOWS:
        return 0
    allowed = {
        "msedge.exe", "chrome.exe", "brave.exe", "brave-browser.exe",
        "chromium.exe", "vivaldi.exe", "opera.exe",
    }
    name = (exe_name or "msedge.exe").lower()
    if name not in allowed:
        name = "msedge.exe"
    killed = 0
    createflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        ps = (
            "Get-CimInstance Win32_Process -Filter \"Name='" + name + "'\" | "
            "Where-Object { $_.CommandLine -like '*ZHSS-Toolbox*' } | "
            "ForEach-Object { $_.ProcessId }"
        )
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=30, creationflags=createflags,
        )
        for token in (out.stdout or "").split():
            token = token.strip()
            if not token.isdigit():
                continue
            res = subprocess.run(
                ["taskkill", "/F", "/PID", token],
                capture_output=True, text=True, timeout=15, creationflags=createflags,
            )
            if res.returncode == 0:
                killed += 1
    except Exception:
        pass
    return killed


def kill_profile_edge() -> int:
    """Backward-compatible helper for the Edge-only code path."""
    return kill_profile_browser("msedge.exe")


# Live native WebView2 helper processes, keyed by storage bucket (usually the
# site host).  Keeping one process per bucket avoids WebView2's exclusive
# user-data-dir lock while preserving cookies/logins for repeat visits.
_NATIVE_WINDOWS: dict[str, subprocess.Popen] = {}


def native_webview_available() -> bool:
    """True when the bundled pywebview/WebView2 helper can be launched."""
    if not IS_WINDOWS:
        return False
    from . import paths
    return (
        (paths.VENDOR_DIR / "webview").is_dir()
        and (paths.PYTHON_DIR / "pythonw.exe").is_file()
        and (paths.APP_DIR / "shell_webview.py").is_file()
    )


def open_native_window(target: str, title: str, *, width: int = 1200,
                       height: int = 820, storage_key: str = "") -> bool:
    """Open `target` in the toolbox's own WebView2 window (no browser chrome).

    This is the native replacement for open_url_window().  Returns False when
    the helper is unavailable, hardware acceleration is disabled (the known
    black-screen case), or the helper exits during startup; callers then fall
    back to the Edge/Chromium app window.
    """
    if not native_webview_available():
        return False
    try:
        from . import config, paths
        app_cfg = config.load_settings().get("app") or {}
        if str(app_cfg.get("shell") or "auto").lower() != "auto":
            return False
        if not bool(app_cfg.get("hardware_acceleration", True)):
            return False
        theme = str(app_cfg.get("theme") or "system").strip().lower()
        light = theme_is_light(theme)
        key = storage_key or "shared"
        bucket = re.sub(r"[^A-Za-z0-9._-]+", "-", key).strip("-.")[:48] or "shared"
        running = _NATIVE_WINDOWS.get(bucket)
        if running is not None and running.poll() is None:
            # Already showing this site: do not spawn a second WebView2 that
            # would fight over the same user-data folder.
            return True
        edition = re.sub(r"[^A-Za-z0-9]+", "", paths.APP_EDITION) or "full"
        storage = (Path(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP")
                        or str(Path.home())) / "ZHSS-Toolbox"
                   / f"webview-site-{edition}-{bucket}")
        storage.mkdir(parents=True, exist_ok=True)
        argv = [
            str(paths.PYTHON_DIR / "pythonw.exe"),
            str(paths.APP_DIR / "shell_webview.py"),
            "--url", target,
            "--title", title or "智恒工具箱",
            "--width", str(max(720, width)),
            "--height", str(max(480, height)),
            "--x", "160", "--y", "90",
            "--background", "#F8F9FC" if light else "#0F131A",
            "--storage", str(storage),
            "--icon", str(paths.WEB_DIR / "assets" / "icon.ico"),
        ]
        proc = subprocess.Popen(argv, cwd=str(paths.APP_ROOT),
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        _NATIVE_WINDOWS[bucket] = proc
        # WebView2 needs a moment to load pythonnet; only a fast exit means
        # the helper could not start at all.
        deadline = time.time() + 1.5
        while time.time() < deadline:
            if proc.poll() is not None:
                _NATIVE_WINDOWS.pop(bucket, None)
                return False
            time.sleep(0.15)
        return True
    except Exception:
        log.exception("native site window launch failed")
        return False


def shell_execute(file: str, params: str = "", cwd: str = "",
                  show: int = 1) -> bool:
    """Launch a GUI program through ShellExecuteW (no shell string parsing)."""
    if not IS_WINDOWS:
        return False
    try:
        rc = shell32.ShellExecuteW(None, "open", str(file), str(params),
                                   str(cwd) or None, int(show))
        return int(rc) > 32
    except Exception:
        log.exception("ShellExecuteW failed for %s", file)
        return False


def open_url_window(target: str) -> bool:
    """Open `target` in a chromeless app window of Edge or another Chromium browser.

    Reuses the toolbox's themed browser profile so the window joins the same
    browser process.  Returns False (caller falls back to the default browser)
    when no Chromium browser is available or the launch fails.
    """
    if not IS_WINDOWS:
        return False
    browser = app_window_executable()
    if not browser:
        return False
    try:
        # Lazy import: winutil must stay dependency-free at module load time.
        from . import config
        app_cfg = config.load_settings().get("app") or {}
        theme = str(app_cfg.get("theme") or "system").strip().lower()
        disable_gpu = (not bool(app_cfg.get("hardware_acceleration", True))
                       or os.environ.get("ZHSS_DISABLE_GPU") == "1")
        suffix = {"light": "light", "dark": "dark"}.get(theme, "system")
        profile_root = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP")
                            or str(Path.home())) / "ZHSS-Toolbox"
        profile = profile_root / (browser_profile_prefix(browser) + "-" + suffix)
        profile.mkdir(parents=True, exist_ok=True)
        # No force flags (same reason as launch_app_window): they pin the
        # process color scheme and break system-theme sync.
        argv = [str(browser), "--app=" + target, "--user-data-dir=" + str(profile),
                "--no-first-run", "--no-default-browser-check"]
        if disable_gpu:
            argv.append("--disable-gpu")
        subprocess.Popen(argv, shell=False)
        return True
    except Exception:
        return False


def force_foreground(hwnd: int) -> bool:
    """Restore and activate a window, bypassing the foreground lock."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        fg = user32.GetForegroundWindow()
        fg_tid = int(user32.GetWindowThreadProcessId(fg, None)) if fg else 0
        cur_tid = int(kernel32.GetCurrentThreadId())
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        if attached:
            user32.AttachThreadInput(fg_tid, cur_tid, False)
        return True
    except Exception:
        return False


def focus_new_window(before: set[int], timeout: float = 2.0) -> bool:
    """Bring the first window opened after `before` to the foreground."""
    if not IS_WINDOWS:
        return False
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        for hwnd in visible_windows():
            if hwnd not in before:
                if force_foreground(hwnd):
                    return True
        time.sleep(0.15)
    return False


def confirm_close_tools(names: list[str], dark: bool = True) -> int:
    """Ask what to do with tools that are still running.

    Returns 6 (Yes = close all tools), 7 (No = keep tools) or 2 (Cancel).
    """
    if not IS_WINDOWS:
        return 7
    try:
        import tkinter as tk
        from tkinter import font as tkfont

        try:
            dpi = int(user32.GetDpiForSystem())
        except Exception:
            dpi = 96
        scale = (dpi / 96.0) if dpi else 1.0
        result: list[int] = []

        root = tk.Tk()
        root.withdraw()
        win = tk.Toplevel(root)
        win.title("智恒工具箱")
        bg = "#0F1216" if dark else "#F5F7FB"
        panel_bg = "#0B0D10" if dark else "#FFFFFF"
        text_main = "#E6EAF0" if dark else "#111827"
        text_muted = "#9AA4B2" if dark else "#4B5563"
        line = "#242A33" if dark else "#DDE3EC"
        select_bg = "#1E2A3D" if dark else "#E8F0FF"
        select_fg = "#FFFFFF" if dark else "#111827"
        btn_bg = "#1B212B" if dark else "#FFFFFF"
        cancel_bg = "#151A22" if dark else "#F1F4F9"
        win.configure(bg=bg)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        width, height = int(500 * scale), int(350 * scale)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"{width}x{height}+{(sw - width) // 2}+{(sh - height) // 2}")

        def done(code: int) -> None:
            if result:
                return
            result.append(code)
            try:
                win.grab_release()
            except Exception:
                pass
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", lambda: done(2))
        try:
            win.tk.call("tk", "scaling", dpi / 72.0)
        except Exception:
            pass
        title_font = tkfont.Font(family="Microsoft YaHei UI", size=13, weight="bold")
        text_font = tkfont.Font(family="Microsoft YaHei UI", size=10)
        btn_font = tkfont.Font(family="Microsoft YaHei UI", size=10)

        tk.Label(win, text="⚠", fg="#F5B544", bg=bg,
                 font=("Segoe UI Emoji", 22)).pack(pady=(int(18 * scale), 0))
        tk.Label(win, text=f"还有 {len(names)} 个工具在运行", fg=text_main,
                 bg=bg, font=title_font).pack(pady=(4, 2))
        tk.Label(win, text="关闭工具箱不会自动结束这些工具，请选择处理方式。",
                 fg=text_muted, bg=bg, font=text_font).pack()

        try:
            icon = Path(__file__).resolve().parents[1] / "web" / "assets" / "icon.ico"
            if icon.exists():
                win.iconbitmap(str(icon))
        except Exception:
            pass

        # Reserve the button bar at the bottom before the expanding list so
        # the buttons are never clipped on smaller screens.
        bar = tk.Frame(win, bg=bg)
        bar.pack(side="bottom", fill="x", padx=int(24 * scale), pady=(0, int(18 * scale)))

        def button(text: str, fg: str, bg: str, code: int) -> None:
            tk.Button(
                bar, text=text, font=btn_font, fg=fg, bg=bg,
                activeforeground=fg, activebackground=bg,
                relief="flat", bd=0, padx=int(14 * scale), pady=int(7 * scale),
                cursor="hand2", command=lambda: done(code),
            ).pack(side="right", padx=(int(8 * scale), 0))

        button("一键关闭并退出", "#FFFFFF", "#D9534F", 6)
        button("仅退出工具箱", text_main, btn_bg, 7)
        button("取消", text_muted, cancel_bg, 2)

        box = tk.Frame(win, bg=panel_bg, highlightbackground=line,
                       highlightthickness=1)
        box.pack(fill="both", expand=True, padx=int(24 * scale), pady=int(12 * scale))
        lb = tk.Listbox(box, bg=panel_bg, fg=text_main,
                        selectbackground=select_bg, selectforeground=select_fg,
                        borderwidth=0, highlightthickness=0, font=text_font,
                        activestyle="none", height=min(6, max(3, len(names))))
        sb = tk.Scrollbar(box, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        for n in names:
            lb.insert("end", "  · " + str(n))
        lb.pack(side="left", fill="both", expand=True, padx=(int(10 * scale), 0), pady=int(8 * scale))
        if len(names) > 6:
            sb.pack(side="right", fill="y")

        win.grab_set()
        win.lift()
        win.focus_force()
        win.after(120, win.focus_force)
        root.mainloop()
        try:
            root.destroy()
        except Exception:
            pass
        return result[0] if result else 2
    except Exception:
        pass

    # Fallback: native MessageBox.
    shown = names[:12]
    lines = "\n".join("· " + str(n) for n in shown)
    more = f"\n… 还有 {len(names) - len(shown)} 个" if len(names) > len(shown) else ""
    text = (
        f"检测到还有 {len(names)} 个工具在运行：\n\n{lines}{more}\n\n"
        "是：一键关闭所有工具并退出\n"
        "否：保留工具，仅关闭工具箱\n"
        "取消：返回工具箱"
    )
    MB_YESNOCANCEL = 0x00000003
    MB_ICONQUESTION = 0x00000020
    MB_TOPMOST = 0x00040000
    MB_SETFOREGROUND = 0x00010000
    result: list[int] = []

    def _show() -> None:
        try:
            result.append(int(user32.MessageBoxW(
                None, text, "智恒工具箱",
                MB_YESNOCANCEL | MB_ICONQUESTION | MB_TOPMOST | MB_SETFOREGROUND,
            )))
        except Exception:
            result.append(7)

    t = threading.Thread(target=_show, daemon=True)
    t.start()
    deadline = time.time() + 4
    while time.time() < deadline and not result:
        hwnd = user32.FindWindowW(None, "智恒工具箱")
        if hwnd:
            force_foreground(int(hwnd))
            try:
                user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
            except Exception:
                pass
        time.sleep(0.3)
    t.join()
    return result[0] if result else 7


def focus_terminal_window(before: set[int], needles: tuple[str, ...], timeout: float = 3.0) -> bool:
    """Bring a just-opened console window in front of the toolbox window."""
    if not IS_WINDOWS:
        return False
    import time
    deadline = time.time() + timeout
    fallback = None
    while time.time() < deadline:
        for hwnd, title in visible_windows().items():
            low = title.lower()
            if any(n.lower() in low for n in needles):
                if hwnd not in before:
                    if force_foreground(hwnd):
                        return True
                elif fallback is None:
                    fallback = hwnd
        time.sleep(0.2)
    return force_foreground(fallback) if fallback else False


def move_window(title: str, x: int, y: int, width: int, height: int) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        user32.MoveWindow(hwnd, int(x), int(y), int(width), int(height), True)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def hide_console() -> None:
    if not IS_WINDOWS:
        return
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            user32.ShowWindow(hwnd, 0)
    except Exception:
        pass
