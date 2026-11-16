from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "启动工具箱.vbs"


def _pick_icon() -> Path:
    for name in ("icon-black.ico", "icon.ico", "icon-a.ico"):
        candidate = ROOT / "App" / "web" / "assets" / name
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            pass
    return ROOT / "App" / "web" / "assets" / "icon-black.ico"


ICON = _pick_icon()
NAME = "智恒工具箱"
DESCRIPTION = "智恒工具箱 · 安全工具 · 一站启动"


def _desktop() -> Path:
    try:
        import win32com.client  # type: ignore
        shell = win32com.client.Dispatch("WScript.Shell")
        return Path(shell.SpecialFolders("Desktop"))
    except Exception:
        return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"


def _vbs_fallback(desktop: Path) -> bool:
    if os.name != "nt":
        return False
    content = (
        'Set sh = CreateObject("WScript.Shell")\r\n'
        'dt = sh.SpecialFolders("Desktop")\r\n'
        f'Set sc = sh.CreateShortcut(dt & "\\{NAME}.lnk")\r\n'
        f'sc.TargetPath = "{TARGET}"\r\n'
        f'sc.WorkingDirectory = "{ROOT}"\r\n'
        f'sc.IconLocation = "{ICON},0"\r\n'
        f'sc.Description = "{DESCRIPTION}"\r\n'
        'sc.Save\r\n'
    )
    path = Path(tempfile.gettempdir()) / "zhss_make_shortcut.vbs"
    path.write_text(content, encoding="utf-16")
    try:
        subprocess.run(["cscript", "//nologo", str(path)], check=False, timeout=30,
                       creationflags=0x08000000)
        return (desktop / f"{NAME}.lnk").exists()
    finally:
        try:
            path.unlink()
        except OSError:
            pass


def main() -> int:
    if not TARGET.exists():
        print(f"启动脚本不存在：{TARGET}")
        return 1
    desktop = _desktop()
    desktop.mkdir(parents=True, exist_ok=True)
    link_path = desktop / f"{NAME}.lnk"
    try:
        import win32com.client  # type: ignore
        shell = win32com.client.Dispatch("WScript.Shell")
        link = shell.CreateShortcut(str(link_path))
        link.TargetPath = str(TARGET)
        link.WorkingDirectory = str(ROOT)
        link.IconLocation = f"{ICON},0"
        link.Description = DESCRIPTION
        link.Save()
    except Exception as exc:
        print(f"win32com 创建失败：{exc}")
        if not _vbs_fallback(desktop):
            print("快捷方式创建失败，可手动把 启动工具箱.vbs 发送到桌面。")
            return 1
    print(f"桌面快捷方式已创建：{link_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
