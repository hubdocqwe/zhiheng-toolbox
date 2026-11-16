from __future__ import annotations

import json
import shutil
from datetime import datetime
from typing import Any

from . import config, paths, processes, storage

BASELINE_FILE = paths.CONFIG_DIR / "baseline.json"
BASELINE_VERSION = 2

# All tools imported on the first day (2026-11-12, both the afternoon batch
# and the evening batch) are the initial toolbox.  Anything added on a later
# day is removed by "restore initial state".
BASELINE_PREFIX = "2026-11-12"


def _blank_usage(tool: dict[str, Any]) -> dict[str, Any]:
    out = dict(tool)
    out["favorite"] = False
    out["usage_count"] = 0
    out["last_run"] = ""
    return out


def _ordered_categories(categories: list[str], tools: list[dict[str, Any]]) -> list[str]:
    wanted: list[str] = []
    for name in categories:
        name = str(name or "").strip()
        if name and name not in wanted:
            wanted.append(name)
    for tool in tools:
        name = str(tool.get("category") or "").strip()
        if name and name not in wanted:
            wanted.append(name)
    # Keep the order used by the current sidebar, then append anything new.
    current = config.load_categories()
    ordered = [name for name in current if name in wanted]
    ordered += [name for name in wanted if name not in ordered]
    return ordered


def load_baseline(write: bool = True) -> dict[str, Any]:
    """Return the initial tool snapshot, creating it on first use."""
    if BASELINE_FILE.exists():
        try:
            data = json.loads(BASELINE_FILE.read_text(encoding="utf-8-sig"))
            if (isinstance(data, dict)
                    and int(data.get("version") or 0) == BASELINE_VERSION
                    and isinstance(data.get("tools"), list)
                    and data["tools"]):
                tools = [_blank_usage(t) for t in data["tools"] if isinstance(t, dict)]
                categories = _ordered_categories(data.get("categories") or [], tools)
                return {
                    "tools": tools,
                    "categories": categories,
                    "fallback": bool(data.get("fallback")),
                }
        except Exception:
            pass

    current = config.load_tools()
    baseline = [
        tool for tool in current
        if str(tool.get("created_at") or "").startswith(BASELINE_PREFIX)
    ]
    fallback = False
    if not baseline:
        # Older/hand-built configs may not carry the original timestamps.  In
        # that case keep the current list and only clear usage data; never
        # silently reduce the toolbox to zero tools.
        baseline = current
        fallback = True
    tools = [_blank_usage(tool) for tool in baseline]
    data = {
        "version": BASELINE_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "fallback": fallback,
        "tools": tools,
        "categories": _ordered_categories([], tools),
    }
    if write:
        storage.save_json_atomic(BASELINE_FILE, data, backup=False)
    return {"tools": tools, "categories": data["categories"], "fallback": fallback}


def _split() -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    base = load_baseline()
    base_tools = base["tools"]
    base_ids = {str(tool.get("id") or "") for tool in base_tools}
    current = config.load_tools()
    current_ids = {str(tool.get("id") or "") for tool in current}
    extras = [tool for tool in current if str(tool.get("id") or "") not in base_ids]
    missing = [tool for tool in base_tools if str(tool.get("id") or "") not in current_ids]
    return base, base_tools, extras, missing


def save_baseline() -> dict[str, Any]:
    """Snapshot the CURRENT toolbox as the new "restore initial state" baseline.

    Lets the user shape the toolbox (add/remove tools, tweak categories) and
    then decide for themselves what the reset target should be.  Usage data is
    blanked in the snapshot, matching a true "fresh start" state.
    """
    tools = config.load_tools()
    categories = config.load_categories()
    data = {
        "version": BASELINE_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "fallback": False,
        "tools": [_blank_usage(tool) for tool in tools],
        "categories": categories,
    }
    storage.save_json_atomic(BASELINE_FILE, data, backup=False)
    return {"tools": len(tools), "created_at": data["created_at"]}


def _baseline_created_at() -> str:
    try:
        raw = json.loads(BASELINE_FILE.read_text(encoding="utf-8-sig"))
        return str(raw.get("created_at") or "")
    except Exception:
        return ""


def preview() -> dict[str, Any]:
    base, base_tools, extras, missing = _split()
    current_categories = config.load_categories()
    base_categories = set(base["categories"])
    remove_categories = [name for name in current_categories if name not in base_categories]
    running = processes.registry.list()
    return {
        "keep": len(base_tools),
        "current": len(config.load_tools()),
        "remove": len(extras),
        "restore": len(missing),
        "remove_names": [str(tool.get("name") or "") for tool in extras],
        "restore_names": [str(tool.get("name") or "") for tool in missing],
        "categories_remove": remove_categories,
        "running": len(running),
        "running_names": [str(item.get("name") or "工具") for item in running],
        "fallback": bool(base["fallback"]),
        "baseline_created": _baseline_created_at(),
    }


def apply() -> dict[str, Any]:
    running = processes.registry.list()
    if running:
        names = "、".join(str(item.get("name") or "工具") for item in running[:6])
        raise RuntimeError(f"有工具正在运行：{names}。请先停止后再恢复。")

    base, base_tools, extras, missing = _split()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = paths.BACKUP_DIR / f"reset-{stamp}"
    backup.mkdir(parents=True, exist_ok=True)
    for name in ("tools.json", "categories.json", "tutorials.json", "settings.json"):
        source = paths.CONFIG_DIR / name
        if source.exists():
            shutil.copy2(source, backup / name)

    base_ids = {str(tool.get("id") or "") for tool in base_tools}
    tools = [_blank_usage(tool) for tool in base_tools]
    categories = _ordered_categories(base["categories"], tools)

    tutorials = config.load_tutorials()
    tutorials = {key: value for key, value in tutorials.items() if key in base_ids}

    settings = config.load_settings()
    ui = settings.setdefault("ui", {})
    if not isinstance(ui, dict):
        ui = {}
        settings["ui"] = ui
    ui["last_filter"] = "all"

    config.save_tools(tools)
    config.save_categories(categories)
    config.save_tutorials(tutorials)
    config.save_settings(settings)

    # No tool is running at this point; drop stale persisted process entries.
    try:
        (paths.DATA_DIR / "processes.json").unlink(missing_ok=True)
    except OSError:
        pass

    summary = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "kept": len(tools),
        "removed": [str(tool.get("name") or "") for tool in extras],
        "restored": [str(tool.get("name") or "") for tool in missing],
        "categories": categories,
    }
    (backup / "reset-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    try:
        backup_display = str(backup.relative_to(paths.APP_ROOT))
    except ValueError:
        backup_display = str(backup)
    return {
        "kept": len(tools),
        "removed": len(extras),
        "restored": len(missing),
        "backup": backup_display,
    }
