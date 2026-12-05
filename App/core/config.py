from __future__ import annotations

import copy
import hashlib
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import paths, storage

CONFIG_LOCK = threading.RLock()

TOOLS_FILE = paths.CONFIG_DIR / "tools.json"
CATEGORIES_FILE = paths.CONFIG_DIR / "categories.json"
TUTORIALS_FILE = paths.CONFIG_DIR / "tutorials.json"
SETTINGS_FILE = paths.CONFIG_DIR / "settings.json"
SNIPPETS_FILE = paths.CONFIG_DIR / "snippets.json"
SNIPPETS_SEED_FILE = paths.APP_DIR / "resources" / "snippets_seed.json"

# Bump when the authorization notice text changes: existing installations will
# be asked to read and accept the new version once.
CONSENT_VERSION = 1

DEFAULT_SETTINGS: dict[str, Any] = {
    "version": 1,
    "app": {
        "name": paths.APP_NAME,
        "name_en": paths.APP_NAME_EN,
        "theme": "system",
        "accent": "blue",
        "density": "comfortable",
        "view": "grid",
        "sort": "default",
        "shell": "auto",
        "close_guard": True,
        "hotkey_enabled": True,
        "hotkey": "Ctrl+Alt+Q",
        "tray_resident": True,
        "hardware_acceleration": True,
        "consent_version": 0,
        "consent_at": "",
        "repo_url": "",
        "repo_label": "开源项目",
    },
    "runtime": {
        "python": "runtime/python3/python.exe",
        "java8": "runtime/Java_path/Java_8_win",
        "java11": "runtime/Java_path/Java_11_win",
        "java17": "runtime/Java_path/Java_17_win",
        "java21": "runtime/Java_path/Java_21_win",
    },
    "launch": {
        "keep_console": True,
        "confirm_run": False,
    },
    "filesearch": {
        "roots": [],
        "scope": "common",
        "backend": "everything",
        "everything_path": "",
        "max_entries": 300000,
        "auto_refresh_hours": 6,
    },
    "translate": {
        "provider": "auto",
        "target": "zh-CN",
    },
    "ui": {
        "last_filter": "all",
        "recent_limit": 12,
    },
}

DEFAULT_CATEGORIES: dict[str, Any] = {"version": 1, "categories": []}
DEFAULT_TOOLS: dict[str, Any] = {"version": 1, "tools": []}
DEFAULT_TUTORIALS: dict[str, Any] = {"version": 1, "items": {}}
DEFAULT_SNIPPETS: dict[str, Any] = {"version": 1, "items": []}

SNIPPET_CATEGORIES = ["网络通信", "系统命令", "Web渗透", "内网渗透", "工具命令", "其他命令"]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _snippet_id(category: str, title: str, command: str) -> str:
    raw = f"{category}\n{title}\n{command}".encode("utf-8", "replace")
    return "snip-" + hashlib.sha256(raw).hexdigest()[:12]


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def ensure_config() -> None:
    paths.ensure_dirs()
    with CONFIG_LOCK:
        if not SETTINGS_FILE.exists():
            storage.save_json_atomic(SETTINGS_FILE, DEFAULT_SETTINGS, backup=False)
        if not CATEGORIES_FILE.exists():
            storage.save_json_atomic(CATEGORIES_FILE, DEFAULT_CATEGORIES, backup=False)
        if not TOOLS_FILE.exists():
            storage.save_json_atomic(TOOLS_FILE, DEFAULT_TOOLS, backup=False)
        if not TUTORIALS_FILE.exists():
            storage.save_json_atomic(TUTORIALS_FILE, DEFAULT_TUTORIALS, backup=False)
        if not SNIPPETS_FILE.exists():
            storage.save_json_atomic(
                SNIPPETS_FILE,
                {"version": 1, "items": seed_snippets()},
                backup=False,
            )


# In-process cache for settings.json, keyed by (mtime_ns, size).  load_settings
# is called dozens of times per /api/state (once per tool via display_command);
# re-reading the file each time was pure disk churn.  External edits still
# invalidate the cache because the key changes.
_SETTINGS_CACHE: dict[str, Any] = {"key": None, "data": None}

# Same cache pattern for the other config JSON files: /api/state re-parses the
# (large) tutorials.json on every call, which showed up as UI lag.
_JSON_CACHE: dict[str, dict[str, Any]] = {}


def _file_key(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _load_cached(path: Path, default: Any) -> Any:
    key = _file_key(path)
    cached = _JSON_CACHE.get(str(path))
    if cached is not None and cached["key"] == key:
        return cached["data"]
    with CONFIG_LOCK:
        cached = _JSON_CACHE.get(str(path))
        if cached is not None and cached["key"] == key:
            return cached["data"]
        data = storage.load_json(path, default)
        _JSON_CACHE[str(path)] = {"key": key, "data": data}
        return data


def _invalidate(path: Path) -> None:
    _JSON_CACHE.pop(str(path), None)


def _settings_file_key() -> tuple[int, int] | None:
    try:
        st = SETTINGS_FILE.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def load_settings() -> dict[str, Any]:
    ensure_config()
    key = _settings_file_key()
    if key is not None and _SETTINGS_CACHE["key"] == key and _SETTINGS_CACHE["data"] is not None:
        return _SETTINGS_CACHE["data"]
    with CONFIG_LOCK:
        key = _settings_file_key()
        if key is not None and _SETTINGS_CACHE["key"] == key and _SETTINGS_CACHE["data"] is not None:
            return _SETTINGS_CACHE["data"]
        data = storage.load_json(SETTINGS_FILE, {})
        if not isinstance(data, dict):
            data = {}
        merged = deep_merge(DEFAULT_SETTINGS, data)
        _SETTINGS_CACHE["key"] = key
        _SETTINGS_CACHE["data"] = merged
        return merged


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    ensure_config()
    merged = deep_merge(DEFAULT_SETTINGS, settings or {})
    with CONFIG_LOCK:
        storage.save_json_atomic(SETTINGS_FILE, merged)
        _SETTINGS_CACHE["key"] = None
        _SETTINGS_CACHE["data"] = None
    return merged


def load_tools() -> list[dict[str, Any]]:
    ensure_config()
    data = _load_cached(TOOLS_FILE, DEFAULT_TOOLS)
    if isinstance(data, list):
        return [t for t in data if isinstance(t, dict)]
    if isinstance(data, dict):
        items = data.get("tools") or data.get("items") or data.get("data") or []
        if isinstance(items, list):
            return [t for t in items if isinstance(t, dict)]
    return []


def save_tools(tools: list[dict[str, Any]]) -> None:
    ensure_config()
    with CONFIG_LOCK:
        storage.save_json_atomic(TOOLS_FILE, {"version": 1, "tools": tools})
    _invalidate(TOOLS_FILE)


def load_categories() -> list[str]:
    ensure_config()
    data = _load_cached(CATEGORIES_FILE, DEFAULT_CATEGORIES)
    items = data.get("categories", []) if isinstance(data, dict) else data
    out: list[str] = []
    if isinstance(items, list):
        for item in items:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                name = str(item.get("name") or "").strip()
                if name:
                    out.append(name)
    seen = set()
    result = []
    for name in out:
        if name not in seen:
            seen.add(name)
            result.append(name)
    return result


def save_categories(categories: list[str]) -> None:
    ensure_config()
    clean = []
    seen = set()
    for c in categories:
        name = str(c or "").strip()
        if name and name not in seen:
            seen.add(name)
            clean.append(name)
    with CONFIG_LOCK:
        storage.save_json_atomic(CATEGORIES_FILE, {"version": 1, "categories": clean})
    _invalidate(CATEGORIES_FILE)


def load_tutorials() -> dict[str, dict[str, Any]]:
    ensure_config()
    data = _load_cached(TUTORIALS_FILE, DEFAULT_TUTORIALS)
    if isinstance(data, dict):
        items = data.get("items", data)
        if isinstance(items, dict):
            return {str(k): v for k, v in items.items() if isinstance(v, dict)}
    return {}


def save_tutorials(items: dict[str, dict[str, Any]]) -> None:
    ensure_config()
    with CONFIG_LOCK:
        storage.save_json_atomic(TUTORIALS_FILE, {"version": 1, "items": items})
    _invalidate(TUTORIALS_FILE)


# ---------------- command snippets ----------------

def normalize_snippet(raw: dict[str, Any], *, builtin: bool = False) -> dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    category = str(data.get("category") or "").strip()[:40] or "其他命令"
    command = str(data.get("command") or data.get("payload") or "").strip()[:12000]
    title = str(data.get("title") or data.get("description") or "").strip()[:120]
    if not title:
        title = command[:60] or "未命名命令"
    tags = data.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    if not isinstance(tags, list):
        tags = []
    clean_tags: list[str] = []
    for tag in tags:
        text = str(tag or "").strip()[:24]
        if text and text not in clean_tags:
            clean_tags.append(text)
    sid = str(data.get("id") or "").strip()
    if not sid:
        sid = _snippet_id(category, title, command)
    now = _now()
    return {
        "id": sid[:64],
        "category": category,
        "title": title,
        "command": command,
        "note": str(data.get("note") or "").strip()[:3000],
        "tags": clean_tags[:8],
        "source": "builtin" if builtin or data.get("source") == "builtin" else str(
            data.get("source") or "user")[:20],
        "favorite": bool(data.get("favorite", False)),
        "usage_count": max(0, _to_int(data.get("usage_count"), 0)),
        "last_used": str(data.get("last_used") or ""),
        "created_at": str(data.get("created_at") or now),
        "updated_at": str(data.get("updated_at") or now),
    }


def seed_snippets() -> list[dict[str, Any]]:
    """Load the bundled built-in command set (uTools 命令手册 import)."""
    try:
        data = storage.load_json(SNIPPETS_SEED_FILE, {"items": []})
    except Exception:
        return []
    items = data.get("items", []) if isinstance(data, dict) else data
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in items if isinstance(items, list) else []:
        item = normalize_snippet(raw, builtin=True)
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        out.append(item)
    return out


def load_snippets() -> list[dict[str, Any]]:
    ensure_config()
    data = _load_cached(SNIPPETS_FILE, DEFAULT_SNIPPETS)
    items = data.get("items", []) if isinstance(data, dict) else data
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in items if isinstance(items, list) else []:
        item = normalize_snippet(raw)
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        out.append(item)
    return out


def save_snippets(items: list[dict[str, Any]]) -> None:
    ensure_config()
    clean: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in items or []:
        item = normalize_snippet(raw)
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        clean.append(item)
    with CONFIG_LOCK:
        storage.save_json_atomic(SNIPPETS_FILE, {"version": 1, "items": clean})
    _invalidate(SNIPPETS_FILE)


def snippet_categories(items: list[dict[str, Any]] | None = None) -> list[str]:
    items = items if items is not None else load_snippets()
    present = {item["category"] for item in items}
    ordered = [c for c in SNIPPET_CATEGORIES if c in present]
    ordered += sorted(c for c in present if c not in ordered)
    return ordered


def snippet_public(item: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe snippet with a stable id."""
    return normalize_snippet(item)


def app_info() -> dict[str, Any]:
    return {
        "name": paths.APP_NAME,
        "name_en": paths.APP_NAME_EN,
        "title": paths.APP_TITLE,
        "company": paths.COMPANY,
        "edition": paths.APP_EDITION,
        "version": paths.VERSION,
        "root": str(paths.APP_ROOT),
        "runtime_dir": str(paths.RUNTIME_DIR),
    }


def config_paths() -> dict[str, str]:
    return {
        "tools": str(TOOLS_FILE),
        "categories": str(CATEGORIES_FILE),
        "tutorials": str(TUTORIALS_FILE),
        "settings": str(SETTINGS_FILE),
        "snippets": str(SNIPPETS_FILE),
    }
