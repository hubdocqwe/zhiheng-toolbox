from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
except Exception:
    pass

import threading

ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = ROOT.parent / "工具箱迁移包"
# Output folder and archive name follow the toolbox FOLDER NAME, so each
# edition (完整版 / 精简版 / …) packs into its own place and never clobbers
# another edition's archive.
OUT = PACKAGE_ROOT / ROOT.name
README_NAME = "打包说明.txt"

# Top-level items packed into the archive.  Everything is stored relative to
# the toolbox ROOT, so extracting the archive INTO a toolbox folder (or into
# an empty new folder) yields a working toolbox directly.
TOP_ITEMS = [
    "App",
    "config",
    "data",
    "runtime",
    "tools",
    "CHANGELOG.md",
    "README.md",
    "VERSION",
    "启动工具箱.lnk",
]

# Old package-layout entries that must not linger in a regenerated package.
LEGACY_PACKAGE_ITEMS = [
    "bin",
    "packages",
    "manifest.json",
    "restore.ps1",
    "恢复工具箱.bat",
    "检查迁移包.bat",
]


def find_7z() -> tuple[Path, Path] | None:
    """Return (7z.exe, SFX self-extract module) when 7-Zip is available.

    Prefers 7z-zh.sfx — the stock GUI module with its dialog texts patched
    in place to Chinese (same byte footprint, so the module behaves
    identically) — and falls back to the untouched 7z.sfx.
    """
    base_candidates = [
        ROOT / "tools" / "ops" / "7-ZipPortable" / "App" / "7-Zip64",
        Path(r"C:\Program Files\7-Zip"),
    ]
    for base in base_candidates:
        exe = base / "7z.exe"
        if not exe.is_file():
            continue
        sfx_zh = base / "7z-zh.sfx"
        sfx = base / "7z.sfx"
        if sfx_zh.is_file():
            return exe, sfx_zh
        if sfx.is_file():
            return exe, sfx
    return None


def _exclusion_args(prefix: str) -> list[str]:
    """Anchored 7z excludes (paths inside the archive carry the toolbox folder
    prefix) — never recursive on bare names, so a tool folder that happens to
    contain run/vendor/backups still ships intact."""
    j = lambda rel: f"-x!{prefix}\\{rel}"
    return [
        "-xr!__pycache__",
        "-xr!*.pyc",
        "-xr!*.pyo",
        "-xr!._*",
        "-xr!.DS_Store",
        j("data\\run"),
        j("data\\duplicates"),
        j("data\\icons"),
        j("data\\instance.json"),
        j("data\\processes.json"),
        j("data\\migration.log"),
        j("data\\migration-last.json"),
        j("data\\migration-progress.json"),
        j("data\\usage.jsonl"),
        j("data\\usage.1.jsonl"),
        j("data\\file-index.json"),
        j("data\\file-index.json.tmp"),
        j("data\\backups"),
        j("tools\\ops\\everything\\Everything.db"),
        j("config\\backups"),
    ]


def _excluded(rel: Path) -> bool:
    """zip fallback counterpart of _exclusion_args (paths relative to ROOT)."""
    parts = rel.parts
    low = [p.lower() for p in parts]
    if "__pycache__" in low:
        return True
    if any(p.endswith(".pyc") or p.endswith(".pyo") for p in low):
        return True
    if any(p.startswith("._") or p == ".DS_Store" for p in low):
        return True
    if low[0] == "logs":
        return True
    if low[0] == "config" and len(low) >= 2 and low[1] == "backups":
        return True
    if low[0] == "data" and len(low) >= 2 and low[1] in {"run", "duplicates", "icons", "backups"}:
        return True
    if rel.as_posix().lower() == "tools/ops/everything/everything.db":
        return True
    if low[0] == "data" and len(low) >= 2 and (
            low[1].startswith("usage.") or low[1].startswith("usage.jsonl")
            or low[1].startswith("file-index.json")):
        return True
    if rel.as_posix().lower() in {
        "data/instance.json", "data/processes.json",
        "data/migration.log", "data/migration-last.json",
        "data/migration-progress.json",
    }:
        return True
    return False


def _progress_path() -> Path:
    return ROOT / "data" / "migration-progress.json"


def _write_progress(percent: int, stage: str) -> None:
    try:
        (ROOT / "data").mkdir(parents=True, exist_ok=True)
        _progress_path().write_text(
            json.dumps({"percent": max(0, min(100, int(percent))), "stage": stage}),
            encoding="utf-8",
        )
    except Exception:
        pass


def _expected_bytes() -> int:
    """Approximate size of everything that will go into the archive, so the
    watchdog thread can turn the growing archive size into a percentage."""
    total = 0
    for item in TOP_ITEMS:
        base = ROOT / item
        if not base.exists():
            continue
        if base.is_file():
            try:
                total += base.stat().st_size
            except OSError:
                pass
            continue
        for child in base.rglob("*"):
            if child.is_file() and not _excluded(child.relative_to(ROOT)):
                try:
                    total += child.stat().st_size
                except OSError:
                    pass
    return total


def _progress_worker(archive: Path, expected: int, stop: threading.Event) -> None:
    while not stop.wait(1.0):
        try:
            cur = archive.stat().st_size if archive.exists() else 0
            _write_progress(min(99, int(cur * 100 / expected)) if expected else 0, "打包中")
        except Exception:
            pass


def _make_stage() -> tuple[Path, Path]:
    """Physical (hardlink) staging copy under <OUT>/_stage/<folder>.

    7-Zip does not traverse directory junctions, so a junction-based prefix
    produced an empty archive.  Hardlinks are near-instant on the same volume
    and 7z packs the staging tree as plain directories; any file that cannot
    be hardlinked falls back to a real copy.
    """
    stage = OUT / "_stage"
    folder = stage / ROOT.name
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)

    def _link_or_copy(src: Path, dst: Path) -> None:
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)

    for item in TOP_ITEMS:
        src = ROOT / item
        dst = folder / item
        if not src.exists():
            continue
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            _link_or_copy(src, dst)
        else:
            shutil.copytree(src, dst, copy_function=_link_or_copy,
                            dirs_exist_ok=True, ignore_dangling_symlinks=True)
    _sanitize_staged_settings(folder)
    return stage, folder


def _sanitize_staged_settings(folder: Path) -> None:
    """Reset acceptance state so a fresh package still shows the auth notice.

    The staging tree is hardlinked, so unlink before writing: this must not
    modify the developer's own config/settings.json.
    """
    path = folder / "config" / "settings.json"
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return
        app = data.setdefault("app", {})
        if isinstance(app, dict):
            app["consent_version"] = 0
            app["consent_at"] = ""
        path.unlink()
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    except Exception:
        print("警告：打包时重置授权状态失败，新用户可能看不到授权提醒")


def _rmtree_retry(path: Path, attempts: int = 4, wait: float = 2.0) -> None:
    """rmtree with retries: right after 7z finishes, the AV may still hold
    handles on freshly written files (stage trees / package dirs), which makes
    a single ignore_errors rmtree silently leave residue behind."""
    import time
    for i in range(attempts):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(wait)
    if path.exists():
        print(f"警告：{path.name} 清理失败（可能被杀软占用），请手动删除")


def _remove_stage(stage: Path, folder: Path) -> None:
    _rmtree_retry(stage)


def make_7z(seven: Path, archive: Path, mx: int, stage: Path, folder: str) -> str:
    archive.parent.mkdir(parents=True, exist_ok=True)
    args = [str(seven), "a", "-t7z", "-sccUTF-8", f"-mx={mx}", str(archive), folder]
    args += _exclusion_args(folder)
    # cwd = stage so the stored paths start with the toolbox folder name.
    # Capture 7z's own output: in detached/GUI launch contexts the inherited
    # stdout is simply lost (no banner in migration.log), and the tail is the
    # only evidence of what 7z actually packed.
    creationflags = 0x08000000 if os.name == "nt" else 0
    proc = subprocess.run(args, cwd=str(stage), shell=False,
                          capture_output=True, creationflags=creationflags)
    out = ((proc.stdout or b"") + (proc.stderr or b"")).decode("utf-8", errors="replace")
    tail = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if proc.returncode != 0:
        for ln in tail[-10:]:
            print("7z> " + ln)
        if archive.is_file() and archive.stat().st_size > 0:
            print(f"警告：{archive.name} 有文件被跳过（7z 退出码 {proc.returncode}）")
            return "warning"
        raise RuntimeError(f"7z 打包失败：{archive.name}（退出码 {proc.returncode}）")
    for ln in tail[-2:]:
        print("7z> " + ln)
    return "ok"


def _build_sfx(sfx_module: Path, archive7z: Path, out_exe: Path, ico: Path | None) -> bool:
    """Assemble the self-extracting exe: SFX module + archive appended AFTER
    the icon is stamped.  The order of the two steps is load-bearing:

    - UpdateResource (icon stamping) rebuilds the PE and silently DELETES any
      overlay bytes, so the icon must be written while the exe is still a
      bare module — appending the archive first produced a 231 KB exe with a
      valid icon but no payload ("Is not archive" on double-click).
    - The stock 7-Zip 22.00 SFX modules (GUI 7z.sfx / console 7zCon.sfx)
      carry no installer-config parser at all (no RunProgram/Directory
      support), so no `;!@Install@!UTF-8!` config is prepended — the module
      locates the payload by scanning for the 7z magic.  The post-extract
      setup (rebuild 启动工具箱.lnk + desktop shortcut) happens on the
      extracted toolbox's first start via winutil.ensure_root_launcher().
    """
    out_exe.parent.mkdir(parents=True, exist_ok=True)
    with open(out_exe, "wb") as w:
        w.write(sfx_module.read_bytes())
    icon_ok = False
    if ico is not None and ico.is_file():
        icon_ok = _set_exe_icon(out_exe, ico)
    with open(out_exe, "ab") as w:
        with open(archive7z, "rb") as r:
            shutil.copyfileobj(r, w, 8 * 1024 * 1024)
    return icon_ok


def _set_exe_icon(exe: Path, ico: Path) -> bool:
    """Replace the SFX stub icon with the toolbox icon (pure Win32
    UpdateResource, no external tools) so the delivered exe shows the A logo."""
    if os.name != "nt":
        return False
    import ctypes
    import struct as _struct

    RT_ICON, RT_GROUP_ICON = 3, 14
    try:
        data = ico.read_bytes()
        if data[0:4] != b"\x00\x00\x01\x00":
            return False
        count = _struct.unpack("<H", data[4:6])[0]
        entries = []
        off = 6
        for _ in range(count):
            w, h, colors, res, planes, bits, size, offset = _struct.unpack("<BBBBHHII", data[off:off + 16])
            entries.append((w, h, colors, res, bits, data[offset:offset + size]))
            off += 16
        if not entries:
            return False

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.BeginUpdateResourceW.restype = ctypes.c_void_p
        kernel32.BeginUpdateResourceW.argtypes = [ctypes.c_wchar_p, ctypes.c_int]
        kernel32.UpdateResourceW.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_uint16, ctypes.c_char_p, ctypes.c_uint32,
        ]
        kernel32.EndUpdateResourceW.argtypes = [ctypes.c_void_p, ctypes.c_int]

        hupd = kernel32.BeginUpdateResourceW(str(exe), False)
        if not hupd:
            return False
        ok = True
        try:
            for i, (w, h, colors, res, bits, blob) in enumerate(entries, start=1):
                if not kernel32.UpdateResourceW(hupd, ctypes.c_void_p(RT_ICON),
                                                ctypes.c_void_p(i), 1033, blob, len(blob)):
                    ok = False
            grp = _struct.pack("<HHH", 0, 1, len(entries))
            for i, (w, h, colors, res, bits, blob) in enumerate(entries, start=1):
                grp += _struct.pack("<BBBBHHII", w, h, colors, res, 1, bits, len(blob), i)
            if not kernel32.UpdateResourceW(hupd, ctypes.c_void_p(RT_GROUP_ICON),
                                            ctypes.c_void_p(1), 1033, grp, len(grp)):
                ok = False
        finally:
            if not kernel32.EndUpdateResourceW(hupd, 0 if ok else 1):
                ok = False
        return ok
    except Exception:
        return False


def make_zip(archive: Path, folder: str) -> None:
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for item in TOP_ITEMS:
            base = ROOT / item
            if not base.exists():
                continue
            if base.is_file():
                zf.write(base, (Path(folder) / base.relative_to(ROOT)).as_posix())
                continue
            for child in sorted(base.rglob("*")):
                if not child.is_file():
                    continue
                rel = child.relative_to(ROOT)
                if _excluded(rel):
                    continue
                zf.write(child, (Path(folder) / rel).as_posix())


def _write_readme() -> None:
    exe_name = ROOT.name + ".exe"
    folder = ROOT.name
    text = f"""智恒工具箱 迁移包（自解压，双击即用）
生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
交付格式：自解压程序 {exe_name}（内置 7z 引擎，无需安装任何解压工具）

使用：
1. 把 {exe_name} 复制/发送到目标设备；
2. 双击运行，选择解压位置——解压后会得到「{folder}」文件夹：
   - 全新部署：解压到桌面等位置，然后双击文件夹里的 启动工具箱.lnk 启动；
     首次启动会自动重建本机快捷方式并在桌面创建「智恒工具箱」快捷方式；
   - 覆盖更新：解压位置选择目标工具箱的上一级目录（文件夹同名时同名覆盖，先退出正在运行的工具箱）；
3. 首次运行被 SmartScreen 拦截时，点"更多信息 → 仍要运行"（未签名属正常）。

注意：
- 不要解压到迁移包文件夹自身。
- 覆盖更新前请确认目标文件夹名称与当前版本一致。
"""
    (OUT / README_NAME).write_text(text, encoding="utf-8")


def main() -> int:
    auto = "--auto" in sys.argv
    print("=" * 60)
    print("智恒工具箱 · 一键打包迁移（解压即用全量包）")
    print("=" * 60)
    print("建议先关闭正在运行的工具，避免文件被占用。")
    print(f"输出目录：{OUT}")
    if auto:
        print("自动模式：开始打包。")
    else:
        try:
            input("按 Enter 开始打包，Ctrl+C 取消...")
        except KeyboardInterrupt:
            print("已取消")
            return 1

    if "--fresh" in sys.argv and OUT.exists():
        print("--fresh：清空已有迁移包，重新生成。")
        shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)

    # Drop legacy package-layout leftovers from previous builds.
    for name in LEGACY_PACKAGE_ITEMS:
        stale = OUT / name
        if stale.exists():
            if stale.is_dir():
                shutil.rmtree(stale, ignore_errors=True)
            else:
                try:
                    stale.unlink()
                except OSError:
                    pass

    seven = find_7z()
    if seven:
        archive = OUT / (ROOT.name + ".7z")
    else:
        archive = OUT / (ROOT.name + ".zip")
    warnings: list[str] = []

    try:
        archive.unlink(missing_ok=True)
    except OSError as exc:
        print(f"无法删除旧归档：{exc}")

    print("打包：完整工具箱 -> " + archive.name)
    stage, folder = _make_stage()
    expected = _expected_bytes()
    stop = threading.Event()
    worker = threading.Thread(target=_progress_worker, args=(archive, expected, stop), daemon=True)
    worker.start()
    try:
        if seven:
            status = make_7z(seven[0], archive, mx=3, stage=stage, folder=ROOT.name)
        else:
            make_zip(archive, ROOT.name)
            status = "ok"
    finally:
        _remove_stage(stage, folder)
        stop.set()
        worker.join(timeout=5)
        _write_progress(100, "完成")
    if status == "warning":
        warnings.append("完整工具箱")
    # Fail loudly instead of shipping a broken package: an archive this small
    # means the staging tree was effectively empty when 7z ran (AV scan lock,
    # staging race — the 0.00 GB failure signature).
    packed = archive.stat().st_size if archive.is_file() else 0
    if packed < max(1024 * 1024, expected // 10):
        raise RuntimeError(
            f"归档体积异常（{packed} 字节，预期约 {expected} 字节）——打包中止，未生成迁移包")

    # Preferred delivery format: a self-extracting exe so students can unpack
    # without installing anything (the Explorer zip handler chokes on tens of
    # thousands of small runtime files).
    total = 0
    deliverable_name = archive.name
    if seven:
        exe = OUT / (ROOT.name + ".exe")
        ico = ROOT / "App" / "web" / "assets" / "icon-black.ico"
        icon_ok = _build_sfx(seven[1], archive, exe, ico=ico)
        print("已写入 exe 图标（A logo）" if icon_ok else "警告：exe 图标写入失败（不影响使用）")
        print("自解压包：" + exe.name)
        # The deliverable must END with the appended archive: verify the 7z
        # magic sits exactly at exe_size - archive_size (an icon stamped
        # afterwards would have deleted the overlay and left a bare module).
        total = exe.stat().st_size
        arch_size = archive.stat().st_size
        with exe.open("rb") as f:
            f.seek(total - arch_size)
            magic = f.read(6)
        if magic != b"7z\xbc\xaf'\x1c":
            raise RuntimeError(
                f"自解压包校验失败：{exe.name} 末尾不是完整归档（{total} 字节）——打包中止")
        deliverable_name = exe.name
        # The deliverable is the exe; drop the intermediate .7z so the
        # package folder stays minimal.
        archive.unlink(missing_ok=True)
    else:
        total = archive.stat().st_size

    _write_readme()

    # Keep the package folder minimal: only the deliverable + the readme.
    deliverables = {README_NAME, ROOT.name + ".exe", ROOT.name + ".zip", ROOT.name + ".7z"}
    for item in OUT.iterdir():
        if item.name not in deliverables:
            if item.is_dir():
                _rmtree_retry(item)
            else:
                try:
                    item.unlink()
                except OSError:
                    pass

    result = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "output": str(OUT),
        "count": 1,
        "size": total,
        "warnings": warnings,
    }
    (ROOT / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "migration-last.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print("=" * 60)
    print(f"完成：{deliverable_name}（{total / (1024 ** 3):.2f} GB）")
    if warnings:
        print(f"警告：{len(warnings)} 个部分存在跳过/权限问题")
    print(f"迁移包：{OUT}")
    print("使用：把归档解压到目标工具箱文件夹覆盖，或解压到新文件夹直接使用。")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n已取消")
        raise SystemExit(1)
    except Exception as exc:
        print(f"\n打包失败：{exc}")
        raise SystemExit(1)
