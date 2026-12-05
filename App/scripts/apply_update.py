"""Apply a small in-place update pack to an existing toolbox installation.

The update pack contains only program code, the bundled WebView2 runtime and
the Everything binaries; the user's tools, settings, snippets and tutorials
are preserved.  Existing config is merged, not overwritten.

This file is also copied to the root of the update pack, so it can run with
the toolbox's own runtime even when that toolbox is an older release.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
except Exception:
    pass

ALLOWED_TOP = {"App", "config", "tools", "VERSION", "CHANGELOG.md", "README.md"}
ALLOWED_TOOLS_PREFIX = ("tools", "ops", "everything")
SKIP_NAMES = {"__pycache__", ".DS_Store"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def _out(message: str) -> None:
    print(message, flush=True)


def _fail(message: str) -> int:
    _out("错误：" + message)
    return 1


def _version_tuple(value: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(value or ""))[:4]]
    return tuple(nums) if nums else (0,)


def _load_json(path: Path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data
    except Exception:
        return default


def _save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


def _inside(base: Path, target: Path) -> bool:
    try:
        return target.resolve().is_relative_to(base.resolve())
    except (OSError, ValueError):
        return False


def _payload_files(payload: Path) -> list[tuple[Path, Path]]:
    """Validate every payload file and return (source, relative path) pairs."""
    files: list[tuple[Path, Path]] = []
    for src in payload.rglob("*"):
        if src.is_symlink():
            raise RuntimeError(f"更新包包含符号链接：{src}")
        if not src.is_file():
            continue
        rel = src.relative_to(payload)
        parts = rel.parts
        if not parts or parts[0] not in ALLOWED_TOP:
            raise RuntimeError(f"更新包包含不允许的路径：{rel}")
        if any(part in {"..", "."} for part in parts):
            raise RuntimeError(f"更新包路径非法：{rel}")
        if src.name in SKIP_NAMES or src.suffix.lower() in SKIP_SUFFIXES:
            continue
        if parts[0] == "tools" and tuple(parts[:3]) != ALLOWED_TOOLS_PREFIX:
            raise RuntimeError(f"更新包包含不允许的工具路径：{rel}")
        files.append((src, rel))
    return files


def _app_running(root: Path) -> bool:
    instance = root / "data" / "instance.json"
    if not instance.is_file():
        return False
    try:
        data = json.loads(instance.read_text(encoding="utf-8-sig"))
        port = int(data.get("port") or 0)
    except Exception:
        return False
    if not (0 < port < 65536):
        return False
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.8):
            return True
    except OSError:
        return False


def _copy_tree(src: Path, dst: Path) -> int:
    count = 0
    for item in src.rglob("*"):
        if item.is_symlink() or not item.is_file():
            continue
        if item.name in SKIP_NAMES or item.suffix.lower() in SKIP_SUFFIXES:
            continue
        rel = item.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
        count += 1
    return count


def _backup(root: Path, version: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = root / "data" / "backups" / f"update-{version}-{stamp}"
    backup.mkdir(parents=True, exist_ok=True)
    _copy_tree(root / "App", backup / "App")
    config_dst = backup / "config"
    config_dst.mkdir(parents=True, exist_ok=True)
    for name in ("tools.json", "categories.json", "baseline.json",
                 "settings.json", "snippets.json", "tutorials.json"):
        src = root / "config" / name
        if src.is_file():
            shutil.copy2(src, config_dst / name)
    for name in ("VERSION", "CHANGELOG.md", "README.md"):
        src = root / name
        if src.is_file():
            shutil.copy2(src, backup / name)
    return backup


def _tool_key(tool: dict) -> str:
    tid = str(tool.get("id") or "").strip()
    if tid:
        return "id:" + tid
    return "k:" + "|".join(str(tool.get(k) or "") for k in
                           ("type", "url", "path", "name"))


def _merge_tools(root: Path, payload: Path) -> tuple[int, int]:
    current_path = root / "config" / "tools.json"
    new_path = payload / "config" / "tools.json"
    current_data = _load_json(current_path, {"version": 1, "tools": []})
    new_data = _load_json(new_path, {"version": 1, "tools": []})
    current = current_data.get("tools") if isinstance(current_data, dict) else []
    new = new_data.get("tools") if isinstance(new_data, dict) else []
    if not isinstance(current, list):
        current = []
    if not isinstance(new, list):
        new = []
    current_map = {_tool_key(t): t for t in current if isinstance(t, dict)}
    added = 0
    updated = 0
    for tool in new:
        if not isinstance(tool, dict):
            continue
        key = _tool_key(tool)
        old = current_map.get(key)
        if old is None:
            current.append(tool)
            current_map[key] = tool
            added += 1
            continue
        # Refresh built-in metadata but keep the user's favorite/path/params.
        changed = False
        for field in ("name", "description", "category", "url"):
            if field in tool and old.get(field) != tool.get(field):
                old[field] = tool.get(field)
                changed = True
        if changed:
            updated += 1
    _save_json(current_path, {
        "version": 1,
        "tools": current,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    })
    return added, updated


def _merge_categories(root: Path, payload: Path) -> int:
    current_path = root / "config" / "categories.json"
    new_path = payload / "config" / "categories.json"
    current_data = _load_json(current_path, {"version": 1, "categories": []})
    new_data = _load_json(new_path, {"version": 1, "categories": []})
    current = current_data.get("categories", []) if isinstance(current_data, dict) else []
    new = new_data.get("categories", []) if isinstance(new_data, dict) else []
    if not isinstance(current, list):
        current = []
    if not isinstance(new, list):
        new = []
    # Keep categories still used by the user's existing tools visible; an old
    # release may have tools in categories that the new default no longer has.
    tools_data = _load_json(root / "config" / "tools.json", {"tools": []})
    tool_items = tools_data.get("tools", []) if isinstance(tools_data, dict) else []
    used_categories = [str((t or {}).get("category") or "").strip()
                       for t in tool_items if isinstance(t, dict)]
    result: list[str] = []
    seen: set[str] = set()
    for item in list(new) + list(current) + used_categories:
        name = str(item or "").strip()
        if name and name not in seen:
            seen.add(name)
            result.append(name)
    _save_json(current_path, {"version": 1, "categories": result})
    return len(result)


def _refresh_baseline(root: Path, payload: Path) -> None:
    src = payload / "config" / "baseline.json"
    if not src.is_file():
        return
    data = _load_json(src, None)
    if not isinstance(data, dict):
        return
    _save_json(root / "config" / "baseline.json", data)


def _merge_settings(root: Path, old_version: tuple[int, ...]) -> None:
    path = root / "config" / "settings.json"
    data = _load_json(path, {})
    if not isinstance(data, dict):
        data = {}
    app = data.setdefault("app", {})
    if not isinstance(app, dict):
        app = data["app"] = {}
    if old_version < (1, 6, 0) and str(app.get("shell") or "edge").lower() in {"edge", ""}:
        app["shell"] = "auto"
    fs = data.setdefault("filesearch", {})
    if not isinstance(fs, dict):
        fs = data["filesearch"] = {}
    if not str(fs.get("backend") or "").strip():
        fs["backend"] = "everything"
    fs.setdefault("everything_path", "")
    if not str(fs.get("scope") or "").strip():
        fs["scope"] = "all"
    _save_json(path, data)


def main() -> int:
    parser = argparse.ArgumentParser(description="智恒工具箱增量更新")
    parser.add_argument("--root", required=True, help="工具箱根目录")
    parser.add_argument("--pack", required=True, help="更新包 update 目录")
    args = parser.parse_args()

    root = Path(args.root).expanduser().resolve()
    payload = Path(args.pack).expanduser().resolve()
    manifest_path = payload.parent / "manifest.json"
    manifest = _load_json(manifest_path, {})
    target_version = str(manifest.get("version") or "").strip()
    min_version = str(manifest.get("min_version") or "1.4.0").strip()

    if not (root / "App" / "app.py").is_file():
        return _fail(f"不是工具箱目录：{root}")
    if "精简版" in root.name:
        return _fail("增量更新仅支持完整版；精简版请使用完整迁移包重新部署")
    if not (root / "runtime" / "python3" / "python.exe").is_file():
        return _fail(f"缺少便携 Python 运行时：{root}")
    if not payload.is_dir() or not target_version:
        return _fail("更新包不完整（缺少 update 目录或 manifest.json）")

    current_version = ""
    try:
        current_version = (root / "VERSION").read_text(encoding="utf-8-sig").strip()
    except OSError:
        pass
    if _version_tuple(current_version) < _version_tuple(min_version):
        return _fail(
            f"当前版本 {current_version or '未知'} 过旧，无法使用增量更新；"
            f"请使用完整迁移包（最低支持 {min_version}）")
    if _app_running(root):
        return _fail("工具箱正在运行，请先从托盘退出工具箱后再更新")

    try:
        files = _payload_files(payload)
    except Exception as exc:
        return _fail(str(exc))
    if not files:
        return _fail("更新包为空")

    _out(f"工具箱：{root}")
    _out(f"当前版本：{current_version or '未知'}  ->  目标版本：{target_version}")
    _out("正在备份当前程序与配置…")
    try:
        backup = _backup(root, current_version or "old")
    except Exception as exc:
        return _fail(f"备份失败，未做任何修改：{exc}")
    _out(f"备份：{backup}")

    # Overlay program files and the bundled Everything binaries first.
    copied = 0
    for src, rel in files:
        if rel.parts[0] == "config":
            continue
        target = root.joinpath(*rel.parts)
        if not _inside(root, target):
            return _fail(f"目标路径越界：{target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(src, target)
        except Exception as exc:
            return _fail(f"写入失败：{rel}（{exc}）")
        copied += 1

    _out("正在合并工具与分类…")
    try:
        added, updated = _merge_tools(root, payload)
        categories = _merge_categories(root, payload)
        _refresh_baseline(root, payload)
        _merge_settings(root, _version_tuple(current_version))
    except Exception as exc:
        return _fail(f"配置合并失败：{exc}")

    result = {
        "ok": True,
        "from": current_version,
        "to": target_version,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "files": copied,
        "tools_added": added,
        "tools_updated": updated,
        "categories": categories,
        "backup": str(backup),
    }
    _save_json(root / "data" / "update-last.json", result)
    _out("")
    _out(f"更新完成：{current_version or '旧版本'} -> {target_version}")
    _out(f"程序文件 {copied} 个；新增工具 {added} 个；更新工具 {updated} 个；分类 {categories} 个")
    _out("请重新启动工具箱。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        _out("已取消")
        raise SystemExit(1)
