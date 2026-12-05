"""Build a small in-place update pack for existing toolbox installations.

Unlike make_migration.py (a ~4 GB full deployment), this pack contains only
program code, App/vendor, Everything binaries and default config templates.
Users extract it anywhere and double-click 应用更新.bat; their tools,
settings, snippets and tutorials are preserved and merged.
"""
from __future__ import annotations

import json
import sys
import zipfile
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[2]
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
OUT = ROOT.parent / "工具箱更新包"
TOP = f"智恒工具箱-更新-{VERSION}"
ZIP = OUT / f"{TOP}.zip"
MIN_VERSION = "1.0.3"

APP_SKIP_NAMES = {"__pycache__", ".DS_Store"}
APP_SKIP_SUFFIXES = {".pyc", ".pyo"}

BAT = r"""@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT="

if exist "%~dp0App\app.py" if exist "%~dp0runtime\python3\python.exe" set "ROOT=%~dp0"
if not defined ROOT if exist "%USERPROFILE%\Desktop\智恒工具箱\App\app.py" set "ROOT=%USERPROFILE%\Desktop\智恒工具箱"
if not defined ROOT for /d %%D in ("%USERPROFILE%\Desktop\*") do (
  if exist "%%D\App\app.py" if exist "%%D\runtime\python3\python.exe" set "ROOT=%%D"
)
if not defined ROOT (
  echo 未自动找到工具箱，请输入完整路径（包含 App 和 runtime 文件夹）：
  set /p ROOT=工具箱路径: 
)
if not exist "%ROOT%\runtime\python3\python.exe" (
  echo 路径不正确：%ROOT%
  pause
  exit /b 1
)

"%ROOT%\runtime\python3\python.exe" "%~dp0apply_update.py" --root "%ROOT%" --pack "%~dp0update"
if errorlevel 1 (
  echo.
  pause
  exit /b 1
)
echo.
echo 更新完成，正在启动工具箱...
start "" "%ROOT%\启动工具箱.lnk"
"""

README = """智恒工具箱 增量更新包
========================

适用：已安装 1.0.3 及以上版本的完整版工具箱。
作用：只替换程序代码、内置 WebView2 组件和 Everything 组件，并合并新版
      默认工具/分类；不会覆盖你的工具路径、设置、命令片段、教程和使用记录。

使用方法
--------
1. 先从托盘退出正在运行的工具箱（不要只关窗口）；
2. 把本压缩包解压到任意位置（不要在压缩包里直接运行）；
3. 双击解压出来的「应用更新.bat」；
4. 脚本会自动查找桌面上的工具箱；找不到时会提示输入路径；
5. 更新完成后会自动启动工具箱。

更新内容
--------
- App\\ 程序代码（含内置 WebView2 依赖 App\\vendor）
- tools\\ops\\everything\\Everything.exe / es.exe / Everything.ini
- 新版默认 config\\tools.json / categories.json / baseline.json（合并模式）
- VERSION / CHANGELOG.md / README.md

不会包含
--------
- 你的工具本体（tools\\ 下的大文件）
- 便携 Python / Java 运行时
- config\\settings.json、snippets.json、tutorials.json
- data\\ 使用记录、文件索引、日志

安全与回滚
----------
- 更新前会备份 App、config 的 JSON、VERSION/CHANGELOG/README 到
  data\\backups\\update-<旧版本>-<时间>\\；
- 如果更新失败，原文件不会被删除，可把备份目录中的内容复制回去；
- 更新脚本会校验更新包路径，只允许写入 App、config、tools\\ops\\everything
  和版本文档，不会写出工具箱目录；
- 旧版本中已下线的内置入口不会自动删除；需要清理时可在工具编辑中删除，
  或在“恢复初始状态”中使用 1.6.1 基线（会按基线恢复工具，请先备份）。
"""


def _skip(path: Path) -> bool:
    return path.name in APP_SKIP_NAMES or path.suffix.lower() in APP_SKIP_SUFFIXES


def _add_file(zf: zipfile.ZipFile, src: Path, arc: str) -> None:
    zf.write(src, arc)


def main() -> int:
    vendor = ROOT / "App" / "vendor" / "webview"
    everything = ROOT / "tools" / "ops" / "everything"
    required = [
        ROOT / "App" / "app.py",
        ROOT / "App" / "shell_webview.py",
        vendor,
        everything / "Everything.exe",
        everything / "es.exe",
        everything / "Everything.ini",
    ]
    missing = [str(p.relative_to(ROOT)) for p in required if not p.exists()]
    if missing:
        print("缺少打包所需文件：")
        for item in missing:
            print("  - " + item)
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    if ZIP.exists():
        try:
            ZIP.unlink()
        except OSError as exc:
            print(f"无法覆盖旧更新包：{exc}")
            return 1

    manifest = {
        "name": "智恒工具箱增量更新包",
        "version": VERSION,
        "min_version": MIN_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "layout": "update/",
    }

    count = 0
    print(f"打包增量更新：{VERSION}")
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED,
                         allowZip64=True, compresslevel=9) as zf:
        # Program code (including vendor and scripts).
        for src in sorted((ROOT / "App").rglob("*")):
            if not src.is_file() or src.is_symlink() or _skip(src):
                continue
            rel = src.relative_to(ROOT).as_posix()
            _add_file(zf, src, f"{TOP}/update/{rel}")
            count += 1

        # Everything binaries (the machine-specific Everything.db is omitted).
        for name in ("Everything.exe", "es.exe", "Everything.ini"):
            src = everything / name
            _add_file(zf, src, f"{TOP}/update/tools/ops/everything/{name}")
            count += 1

        # Default config templates are merged by apply_update.py.
        for name in ("tools.json", "categories.json", "baseline.json"):
            src = ROOT / "config" / name
            if src.is_file():
                _add_file(zf, src, f"{TOP}/update/config/{name}")
                count += 1

        for name in ("VERSION", "CHANGELOG.md", "README.md"):
            src = ROOT / name
            if src.is_file():
                _add_file(zf, src, f"{TOP}/update/{name}")
                count += 1

        _add_file(zf, ROOT / "App" / "scripts" / "apply_update.py",
                  f"{TOP}/apply_update.py")
        zf.writestr(f"{TOP}/应用更新.bat", BAT)
        zf.writestr(f"{TOP}/更新说明.txt", README)
        zf.writestr(f"{TOP}/manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        count += 4

    size = ZIP.stat().st_size
    print(f"完成：{ZIP}")
    print(f"条目：{count} 个；大小：{size / (1024 * 1024):.1f} MB")
    print("分发时只发这个 zip；用户解压后运行「应用更新.bat」。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(1)
    except Exception as exc:
        print(f"打包失败：{exc}")
        raise SystemExit(1)
