from __future__ import annotations

import copy
import threading
from pathlib import Path
from typing import Any

from . import paths, storage

CONFIG_LOCK = threading.RLock()

TOOLS_FILE = paths.CONFIG_DIR / "tools.json"
CATEGORIES_FILE = paths.CONFIG_DIR / "categories.json"
TUTORIALS_FILE = paths.CONFIG_DIR / "tutorials.json"
SETTINGS_FILE = paths.CONFIG_DIR / "settings.json"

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
        "shell": "edge",
        "close_guard": True,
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
    "ui": {
        "last_filter": "all",
        "recent_limit": 12,
    },
}

DEFAULT_CATEGORIES: dict[str, Any] = {"version": 1, "categories": []}
DEFAULT_TOOLS: dict[str, Any] = {"version": 1, "tools": []}
DEFAULT_TUTORIALS: dict[str, Any] = {"version": 1, "items": {}}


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
    }
