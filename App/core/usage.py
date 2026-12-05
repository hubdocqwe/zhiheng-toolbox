from __future__ import annotations

import csv
import io
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from . import paths

USAGE_FILE = paths.DATA_DIR / "usage.jsonl"
USAGE_BACKUP = paths.DATA_DIR / "usage.1.jsonl"
MAX_BYTES = 2 * 1024 * 1024

# Keep this list small and stable: the UI groups by these buckets.
KINDS = {
    "app_start": "启动",
    "tool_run": "工具启动",
    "tool_stop": "工具停止",
    "snippet_copy": "片段复制",
    "snippet_save": "片段保存",
    "snippet_delete": "片段删除",
    "file_open": "文件打开",
    "file_reveal": "文件定位",
    "translate": "翻译",
    "codec": "编解码",
    "consent": "授权确认",
    "hotkey": "快捷键呼出",
    "settings": "设置变更",
}

_lock = threading.Lock()


def _entry(kind: str, name: str = "", detail: str = "", ok: bool = True) -> dict[str, Any]:
    kind = str(kind or "").strip() or "other"
    return {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "kind": kind[:32],
        "name": str(name or "")[:160],
        "detail": str(detail or "")[:500],
        "ok": bool(ok),
    }


def _rotate_if_needed() -> None:
    try:
        if USAGE_FILE.exists() and USAGE_FILE.stat().st_size > MAX_BYTES:
            try:
                if USAGE_BACKUP.exists():
                    USAGE_BACKUP.unlink()
            except OSError:
                pass
            USAGE_FILE.replace(USAGE_BACKUP)
    except OSError:
        pass


def record(kind: str, name: str = "", detail: str = "", ok: bool = True) -> dict[str, Any]:
    """Append one local audit line.  Never pass secrets or command text here."""
    item = _entry(kind, name, detail, ok)
    with _lock:
        try:
            paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
            _rotate_if_needed()
            with USAGE_FILE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        except OSError:
            pass
    return item


def _read_lines(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(data, dict) and data.get("ts"):
                    out.append(data)
    except OSError:
        pass
    return out


def read(limit: int = 200, kind: str = "", query: str = "") -> dict[str, Any]:
    limit = max(1, min(1000, int(limit or 200)))
    kind = str(kind or "").strip()
    query = str(query or "").strip().lower()
    with _lock:
        items = _read_lines(USAGE_BACKUP) + _read_lines(USAGE_FILE)
    if kind and kind != "all":
        items = [i for i in items if str(i.get("kind") or "") == kind]
    if query:
        needle = query
        items = [
            i for i in items
            if needle in str(i.get("name") or "").lower()
            or needle in str(i.get("detail") or "").lower()
            or needle in str(i.get("kind") or "").lower()
        ]
    today = datetime.now().date().isoformat()
    today_count = sum(1 for i in items if str(i.get("ts") or "").startswith(today))
    items = items[-limit:]
    items.reverse()
    return {
        "ok": True,
        "items": items,
        "total": len(items),
        "today": today_count,
        "kinds": [{"id": k, "label": v} for k, v in KINDS.items()],
        "file": str(USAGE_FILE),
        "limit": limit,
    }


def clear() -> int:
    removed = 0
    with _lock:
        for path in (USAGE_FILE, USAGE_BACKUP):
            try:
                if path.exists():
                    with path.open("r", encoding="utf-8", errors="replace") as fh:
                        removed += sum(1 for _ in fh)
                    path.unlink()
            except OSError:
                pass
    return removed


def export(target: str, fmt: str = "csv") -> int:
    with _lock:
        items = _read_lines(USAGE_BACKUP) + _read_lines(USAGE_FILE)
    target_path = Path(target)
    fmt = (fmt or "csv").lower()
    if fmt == "json":
        target_path.write_text(
            json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["时间", "类型", "名称", "详情", "成功"])
        for item in items:
            writer.writerow([
                item.get("ts", ""),
                KINDS.get(str(item.get("kind") or ""), item.get("kind", "")),
                item.get("name", ""),
                item.get("detail", ""),
                "是" if item.get("ok", True) else "否",
            ])
        target_path.write_text(buf.getvalue(), encoding="utf-8-sig")
    return len(items)
