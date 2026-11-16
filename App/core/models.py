from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import paths

VALID_TYPES = {"exe", "jar", "py", "bat", "ps1", "vbs", "lnk", "url", "cmd"}
EXT_TYPE = {
    ".exe": "exe",
    ".jar": "jar",
    ".py": "py",
    ".pyw": "py",
    ".bat": "bat",
    ".cmd": "bat",
    ".ps1": "ps1",
    ".vbs": "vbs",
    ".lnk": "lnk",
    ".url": "url",
}
FILE_TYPES = {"exe", "jar", "py", "bat", "ps1", "vbs", "lnk", "cmd"}
RUNTIME_TYPES = {"auto", "python", "java8", "java11", "java17", "java21", "java25"}


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _to_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def detect_type(path: str = "", url: str = "") -> str:
    if url and not path:
        return "url"
    ext = Path(path or "").suffix.lower()
    return EXT_TYPE.get(ext, "exe")


def default_run_mode(tool_type: str) -> str:
    if tool_type in {"py", "bat", "ps1", "cmd"}:
        return "console"
    if tool_type == "jar":
        return "gui"
    if tool_type in {"vbs", "lnk", "url"}:
        return "gui"
    return "gui"


def default_runtime(tool_type: str, path: str = "") -> str:
    if tool_type == "py":
        return "python"
    if tool_type == "jar":
        return "auto"
    return ""


def normalize_tool(data: dict[str, Any], existing: dict[str, Any] | None = None,
                   touch: bool = True) -> dict[str, Any]:
    base = dict(existing or {})
    for key, value in (data or {}).items():
        base[key] = value

    tool_type = str(base.get("type") or "").strip().lower()
    path = str(base.get("path") or "").strip()
    url = str(base.get("url") or "").strip()
    if tool_type not in VALID_TYPES:
        tool_type = detect_type(path, url)
    if tool_type == "cmd":
        tool_type = "bat"

    name = str(base.get("name") or "").strip()
    if not name:
        if path:
            name = Path(path).stem
        elif url:
            name = url.split("//")[-1].split("/")[0]
        else:
            name = "未命名工具"

    if path and not paths.is_url(path):
        path = paths.path_for_save(path)
    if url and not (url.startswith("http://") or url.startswith("https://")):
        url = "https://" + url.lstrip("/")

    run_mode = str(base.get("run_mode") or "auto").strip().lower()
    if run_mode not in {"auto", "console", "gui"}:
        run_mode = "auto"
    if run_mode == "auto":
        run_mode = default_run_mode(tool_type)

    runtime = str(base.get("runtime") or "").strip().lower()
    if tool_type == "py":
        runtime = "python"
    elif tool_type == "jar":
        if runtime not in RUNTIME_TYPES or runtime == "python":
            runtime = "auto"
    elif tool_type == "bat":
        if runtime not in RUNTIME_TYPES or runtime == "python":
            runtime = ""
    else:
        runtime = ""

    tags = base.get("tags") or []
    if not isinstance(tags, list):
        tags = [str(tags)]
    tags = [str(t).strip()[:24] for t in tags if str(t).strip()][:8]

    source = "web" if tool_type == "url" else ("external" if path and not paths.is_inside_root(path) else "local")

    # The admin flag is explicit-only (checkbox in the editor, curated scanner
    # metadata).  Inferring it from the description ("建议管理员模式运行更佳")
    # used to silently auto-elevate ordinary tools with an admin *mention*.
    admin_required = bool(base.get("admin_required", False))

    tool = {
        "id": str(base.get("id") or uuid.uuid4().hex),
        "name": name[:120],
        "category": str(base.get("category") or "").strip()[:60],
        "type": tool_type,
        "path": path,
        "url": url,
        "params": str(base.get("params") or "").strip(),
        "program_args": str(base.get("program_args") or base.get("params") or "").strip(),
        "jvm_args": str(base.get("jvm_args") or "").strip(),
        "cwd": paths.path_for_save(base.get("cwd") or "") if base.get("cwd") else "",
        "run_mode": run_mode,
        "runtime": runtime,
        "admin_required": admin_required,
        "description": str(base.get("description") or "").strip()[:2000],
        "first_run_note": str(base.get("first_run_note") or "").strip()[:500],
        "tags": tags,
        "favorite": bool(base.get("favorite", False)),
        "usage_count": _to_int(base.get("usage_count")),
        "last_run": str(base.get("last_run") or ""),
        "icon": str(base.get("icon") or ""),
        "source": source,
        "created_at": str(base.get("created_at") or now_iso()),
        "updated_at": now_iso() if touch else str(base.get("updated_at") or base.get("created_at") or now_iso()),
    }
    return tool


def tool_abs_path(tool: dict[str, Any]) -> Path | None:
    return paths.resolve_path(tool.get("path") or "")


def tool_exists(tool: dict[str, Any]) -> bool:
    if tool.get("type") == "url":
        return bool(tool.get("url"))
    p = tool_abs_path(tool)
    return bool(p and p.is_file())


def public_tool(tool: dict[str, Any], tutorial_meta: dict[str, Any] | None = None,
                demo: bool = False, running: bool = False) -> dict[str, Any]:
    out = dict(tool)
    p = tool_abs_path(tool)
    exists = tool_exists(tool)
    size = 0
    mtime = ""
    if p and p.exists():
        try:
            if p.is_file():
                st = p.stat()
                size = st.st_size
                mtime = datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")
            elif p.is_dir():
                mtime = datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")
        except OSError:
            pass
    if demo and tool.get("type") != "url":
        exists = True
        size = size or 1024 * 1024
        mtime = mtime or now_iso()
    out.update({
        "abs_path": str(p) if p else "",
        "path_display": str(p) if p else (tool.get("url") or ""),
        "exists": exists,
        "size": size,
        "mtime": mtime,
        "running": running,
        "tutorial": tutorial_meta or {"summary": "", "command_count": 0, "has_content": False},
    })
    return out


def normalize_tutorial(data: dict[str, Any] | None) -> dict[str, Any]:
    data = data or {}
    commands = []
    for cmd in data.get("commands") or []:
        if not isinstance(cmd, dict):
            continue
        text = str(cmd.get("command") or "").strip()
        if not text:
            continue
        kind = str(cmd.get("kind") or "full").lower()
        if kind not in {"full", "params"}:
            kind = "full"
        commands.append({
            "id": str(cmd.get("id") or uuid.uuid4().hex),
            "label": str(cmd.get("label") or "示例").strip()[:80],
            "command": text[:4000],
            "note": str(cmd.get("note") or "").strip()[:500],
            "kind": kind,
            "source": str(cmd.get("source") or "").strip()[:40],
        })
    links = []
    for link in data.get("links") or []:
        if isinstance(link, dict) and link.get("url"):
            links.append({
                "label": str(link.get("label") or link.get("url")).strip()[:80],
                "url": str(link.get("url")).strip()[:2000],
            })
    return {
        "summary": str(data.get("summary") or "").strip()[:500],
        "commands": commands[:30],
        "content": str(data.get("content") or "").strip()[:262144],
        "links": links[:20],
        "source": str(data.get("source") or "").strip()[:40],
        "updated_at": str(data.get("updated_at") or now_iso()),
    }
