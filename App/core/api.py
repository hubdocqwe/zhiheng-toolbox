from __future__ import annotations

import functools
import hashlib
import json
import logging
import zlib
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import (config, filesearch, launcher, models, paths, processes, scanner,
               storage, translate, tutorials, usage, winutil)
from .env import runtime

log = logging.getLogger("zhss.api")


def _norm_path_key(value: Any) -> str:
    """Normalize a stored path for duplicate comparison (case, slashes)."""
    return os.path.normcase(str(value or "").replace("/", "\\"))


# Serializes every read-modify-write cycle on tools/categories/tutorials/
# settings.  Slow operations (file dialogs, taskkill, directory scans) are
# deliberately kept OUTSIDE this lock by their handlers.
_API_LOCK = threading.RLock()


def _atomic(fn):
    """Run an API handler holding the config write lock."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with _API_LOCK:
            return fn(self, *args, **kwargs)
    return wrapper


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class ApiContext:
    def __init__(self, dev: bool, demo: bool, shutdown) -> None:
        self.dev = dev
        self.demo = demo
        self.shutdown = shutdown
        self.started_at = time.time()
        # Set by the native close-button guard; consumed by the page's
        # long-poll so it can show the in-page quit dialog.
        self.close_intent = threading.Event()
        self.quitting = False
        self.reopening = False
        self.frameless = False
        self.migrate_proc: subprocess.Popen | None = None
        self.migrate_started = 0.0
        # Global-hotkey / tray summon: the page holds a long-poll so an
        # already-open window can react without reloading.
        self.summon_event = threading.Event()
        self.summon_mode = "palette"
        self.hide_requested = False
        self.hotkey = None  # HotkeyService, injected by ToolboxApp
        # Page-load handshake for the native WebView2 window: a blank WebView2
        # shell still owns a titled window, so window existence alone cannot
        # prove the app actually rendered.
        self.window_ready_token = ""
        self.window_ready_at = 0.0
        # ToolboxApp injects this so /api/restart can release the native
        # WebView2 helper before the restart script kills the main process.
        self.prepare_restart = None

    def trigger_summon(self, mode: str = "palette") -> None:
        self.summon_mode = str(mode or "palette")
        self.summon_event.set()


class Api:
    def __init__(self, ctx: ApiContext) -> None:
        self.ctx = ctx

    # ---------- helpers ----------
    def _tools(self) -> list[dict[str, Any]]:
        return [models.normalize_tool(t, t, touch=False) for t in config.load_tools()]

    def _find_tool(self, tool_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        tools = self._tools()
        for tool in tools:
            if tool.get("id") == tool_id:
                return tool, tools
        raise ApiError("工具不存在", 404)

    def _save_tools(self, tools: list[dict[str, Any]]) -> None:
        config.save_tools(tools)

    def _ensure_category(self, category: str) -> None:
        category = (category or "").strip()
        if not category:
            return
        categories = config.load_categories()
        if category not in categories:
            categories.append(category)
            config.save_categories(categories)

    def _state_tools(self) -> list[dict[str, Any]]:
        tools = self._tools()
        running = processes.registry.running_tool_ids()
        tutorials_map = config.load_tutorials()
        out = []
        for tool in tools:
            meta = models.normalize_tutorial(tutorials_map.get(tool["id"]) or {})
            meta_info = {
                "summary": meta.get("summary") or "",
                "command_count": len(meta.get("commands") or []),
                "has_content": bool(meta.get("content") or meta.get("commands")),
                "command_labels": [c.get("label") or "" for c in (meta.get("commands") or [])[:10]],
            }
            # Compact text index so client-side search can also match command
            # bodies and tutorial content without shipping the full text.
            blob = " ".join([
                meta.get("summary") or "",
                " ".join(str(c.get("command") or "") for c in (meta.get("commands") or [])),
                str(meta.get("content") or "")[:2000],
            ])
            meta_info["search_blob"] = " ".join(blob.split()).lower()[:4000]
            out.append(models.public_tool(
                tool, tutorial_meta=meta_info, demo=self.ctx.demo,
                running=tool["id"] in running,
            ))
            out[-1]["launch_command"] = launcher.display_command(tool)
        return out

    def state(self) -> dict[str, Any]:
        tools = self._state_tools()
        categories = config.load_categories()
        settings = config.load_settings()
        counts_by_cat: dict[str, int] = {}
        avail_by_cat: dict[str, int] = {}
        avail_total = 0
        for t in tools:
            cat = t.get("category") or ""
            counts_by_cat[cat] = counts_by_cat.get(cat, 0) + 1
            # Sidebar badges count tools that can actually run right now: in a
            # stripped-down distribution the manifest lists tools whose files
            # were not shipped, and counting them would mislead the user.
            if t.get("exists"):
                avail_by_cat[cat] = avail_by_cat.get(cat, 0) + 1
                avail_total += 1
        category_items = [
            {"name": c, "count": counts_by_cat.get(c, 0), "available": avail_by_cat.get(c, 0)}
            for c in categories
        ]
        recent = sorted(
            [t for t in tools if t.get("last_run")],
            key=lambda t: t.get("last_run") or "",
            reverse=True,
        )
        recent_ids = [t["id"] for t in recent]
        app_settings = settings.get("app") or {}
        consent_version = int(app_settings.get("consent_version") or 0)
        snippets = config.load_snippets()
        hotkey_status = (self.ctx.hotkey.status() if self.ctx.hotkey
                         else {"supported": False, "enabled": False, "registered": False,
                               "tray": False, "combo": "", "error": "未启用"})
        return {
            "ok": True,
            "app": dict(
                config.app_info(),
                demo=self.ctx.demo,
                dev=self.ctx.dev,
                pid=os.getpid(),
                platform=sys.platform,
                frameless=self.ctx.frameless,
                system_theme="dark" if not winutil.theme_is_light("system") else "light",
            ),
            "settings": settings,
            "categories": category_items,
            "tools": tools,
            "recent_ids": recent_ids,
            "counts": {
                "all": len(tools),
                "available": avail_total,
                "favorites": sum(1 for t in tools if t.get("favorite")),
                "recent": len(recent),
                "uncategorized": counts_by_cat.get("", 0),
                "uncategorized_available": avail_by_cat.get("", 0),
            },
            "has_categories": bool(categories),
            "has_uncategorized": counts_by_cat.get("", 0) > 0,
            "runtime": runtime.detect_all(),
            "processes": processes.registry.list(),
            "consent": {
                "required": consent_version < config.CONSENT_VERSION,
                "version": config.CONSENT_VERSION,
                "accepted_version": consent_version,
                "accepted_at": str(app_settings.get("consent_at") or ""),
            },
            "snippets_count": len(snippets),
            "snippet_categories": config.snippet_categories(snippets),
            "hotkey": hotkey_status,
            "filesearch": filesearch.light_status(),
            "translate": {
                "provider": str((settings.get("translate") or {}).get("provider") or "auto"),
                "target": str((settings.get("translate") or {}).get("target") or "zh-CN"),
                "languages": translate.languages(),
            },
            "paths": {
                "root": str(paths.APP_ROOT),
                "tools": str(paths.TOOLS_DIR),
                "runtime": str(paths.RUNTIME_DIR),
                "config": str(paths.CONFIG_DIR),
                "logs": str(paths.LOG_DIR),
            },
        }

    # ---------- tools ----------
    @_atomic
    def save_tool(self, body: dict[str, Any]) -> dict[str, Any]:
        tools = self._tools()
        tool_id = str(body.get("id") or "").strip()
        existing = None
        if tool_id:
            for t in tools:
                if t.get("id") == tool_id:
                    existing = t
                    break
            if existing is None:
                raise ApiError("要编辑的工具不存在", 404)
        tool = models.normalize_tool(body, existing)
        if not tool["name"]:
            raise ApiError("请填写工具名称")
        if tool["type"] == "url":
            if not tool["url"]:
                raise ApiError("网页工具需要填写 URL")
        elif not tool["path"]:
            raise ApiError("请选择工具文件")
        for t in tools:
            if t.get("id") != tool["id"] and t.get("name", "").lower() == tool["name"].lower():
                raise ApiError(f"工具名称已存在：{tool['name']}")
        self._ensure_category(tool.get("category") or "")
        if existing is None:
            tools.append(tool)
        else:
            for i, t in enumerate(tools):
                if t.get("id") == tool["id"]:
                    tools[i] = tool
                    break
        self._save_tools(tools)
        if existing is None:
            tutorial = tutorials.get(tool["id"])
            if not tutorial.get("content") and not tutorial.get("commands"):
                tutorials.save(tool["id"], {
                    "summary": tool.get("description") or "",
                    "content": tutorials.template(tool),
                    "source": "template",
                })
        return {"ok": True, "tool": models.public_tool(tool, demo=self.ctx.demo)}

    def delete_tool(self, tool_id: str) -> dict[str, Any]:
        # Stop any running instance first; taskkill can take seconds, so keep
        # it outside the config lock.
        try:
            processes.registry.stop_tool(tool_id)
        except Exception:
            log.exception("failed to stop tool before delete: %s", tool_id)
        with _API_LOCK:
            tool, tools = self._find_tool(tool_id)
            tools = [t for t in tools if t.get("id") != tool_id]
            self._save_tools(tools)
            tutorials.delete(tool_id)
        return {"ok": True, "deleted": tool.get("name")}

    @_atomic
    def favorite_tool(self, tool_id: str) -> dict[str, Any]:
        tool, tools = self._find_tool(tool_id)
        tool["favorite"] = not bool(tool.get("favorite"))
        tool["updated_at"] = models.now_iso()
        for i, t in enumerate(tools):
            if t.get("id") == tool_id:
                tools[i] = tool
                break
        self._save_tools(tools)
        return {"ok": True, "favorite": tool["favorite"]}

    @_atomic
    def duplicate_tool(self, tool_id: str) -> dict[str, Any]:
        tool, tools = self._find_tool(tool_id)
        clone = dict(tool)
        clone["id"] = uuid.uuid4().hex
        clone["name"] = (tool.get("name") or "工具") + " 副本"
        clone["favorite"] = False
        clone["usage_count"] = 0
        clone["last_run"] = ""
        clone["created_at"] = models.now_iso()
        clone["updated_at"] = models.now_iso()
        tools.append(clone)
        self._save_tools(tools)
        t = tutorials.get(tool_id)
        if t.get("content") or t.get("commands"):
            tutorials.save(clone["id"], t)
        return {"ok": True, "tool": models.public_tool(clone, demo=self.ctx.demo)}

    def run_tool(self, tool_id: str, body: dict[str, Any]) -> dict[str, Any]:
        tool, _ = self._find_tool(tool_id)
        if self.ctx.demo:
            return {"ok": True, "demo": True, "message": "演示模式不会启动真实进程"}
        if (config.load_settings().get("launch") or {}).get("confirm_run") and not body.get("confirm"):
            return {
                "ok": False,
                "need_confirm": True,
                "error": "运行前请确认你已获得目标系统的授权",
            }
        params_override = body.get("params_override") or None
        admin = bool(body.get("admin"))
        # Launch outside the lock: build_plan may inspect a large jar or probe
        # runtimes on first use, which must not block other API calls.
        try:
            result = launcher.launch(tool, params_override=params_override, admin=admin)
        except Exception as exc:
            usage.record("tool_run", tool.get("name"), str(exc)[:300], ok=False)
            raise
        usage.record("tool_run", tool.get("name"),
                     f"{tool.get('type')} · {result.get('mode') or ''}".strip())
        with _API_LOCK:
            tools = self._tools()
            for i, t in enumerate(tools):
                if t.get("id") == tool_id:
                    t["usage_count"] = int(t.get("usage_count") or 0) + 1
                    t["last_run"] = models.now_iso()
                    t["updated_at"] = models.now_iso()
                    break
            self._save_tools(tools)
        return {"ok": True, **result}

    @_atomic
    def stop_tool(self, tool_id: str) -> dict[str, Any]:
        tool, _ = self._find_tool(tool_id)
        stopped, failed, cancelled = processes.registry.stop_tool(tool_id)
        if not cancelled:
            usage.record("tool_stop", tool.get("name"),
                         f"停止 {stopped} 个进程" + (f"，失败 {failed}" if failed else ""))
        return {"ok": True, "stopped": stopped, "failed": failed, "cancelled": bool(cancelled)}

    @_atomic
    def clear_recent(self, tool_id: str) -> dict[str, Any]:
        """Remove a tool from the "最近启动" list without touching the tool."""
        with _API_LOCK:
            tools = self._tools()
            for t in tools:
                if t.get("id") == tool_id:
                    t["last_run"] = ""
                    t["updated_at"] = models.now_iso()
                    break
            self._save_tools(tools)
        return {"ok": True}

    # ---------- relocate ----------
    @_atomic
    def relocate_tool(self, tool_id: str, body: dict[str, Any]) -> dict[str, Any]:
        new_path = str(body.get("path") or "").strip()
        if not new_path:
            raise ApiError("请选择新的工具文件")
        tools = self._tools()
        tool = next((t for t in tools if t.get("id") == tool_id), None)
        if tool is None:
            raise ApiError("工具不存在", 404)
        resolved = paths.resolve_path(new_path)
        if not resolved or not resolved.is_file():
            raise ApiError("文件不存在：" + new_path)
        tool["path"] = paths.path_for_save(new_path)
        # Keep the entry usable if the user picked a file of another type.
        ext = resolved.suffix.lower()
        mapped = models.EXT_TYPE.get(ext)
        if mapped and mapped != tool.get("type"):
            tool["type"] = mapped
            if tool.get("runtime") == "python" and mapped != "py":
                tool["runtime"] = ""
        tool["source"] = "external" if not paths.is_inside_root(tool["path"]) else "local"
        tool["updated_at"] = models.now_iso()
        self._save_tools(tools)
        return {"ok": True, "tool": models.public_tool(tool)}

    def reveal_tool(self, tool_id: str) -> dict[str, Any]:
        tool, _ = self._find_tool(tool_id)
        p = paths.resolve_path(tool.get("path") or "")
        if not p:
            raise ApiError("工具路径为空")
        launcher.open_folder(p)
        usage.record("file_open", tool.get("name"), "打开目录")
        return {"ok": True}

    def open_terminal(self, tool_id: str, body: dict[str, Any]) -> dict[str, Any]:
        tool, _ = self._find_tool(tool_id)
        p = paths.resolve_path(tool.get("path") or "")
        if not p:
            raise ApiError("工具路径为空")
        launcher.open_terminal(p, shell=str(body.get("shell") or "cmd"))
        usage.record("file_open", tool.get("name"), "terminal")
        return {"ok": True}

    # ---------- command snippets ----------
    def snippets_list(self) -> dict[str, Any]:
        items = config.load_snippets()
        return {"ok": True, "items": items, "categories": config.snippet_categories(items)}

    @_atomic
    def snippet_save(self, body: dict[str, Any]) -> dict[str, Any]:
        raw = body.get("item") if isinstance(body.get("item"), dict) else body
        if not isinstance(raw, dict):
            raise ApiError("片段内容不正确")
        items = config.load_snippets()
        sid = str(raw.get("id") or "").strip()
        index = next((i for i, item in enumerate(items) if item.get("id") == sid), -1) if sid else -1
        if index >= 0:
            merged = dict(items[index])
            merged.update(raw)
            merged["id"] = sid
            merged["updated_at"] = models.now_iso()
            saved = config.normalize_snippet(merged)
            items[index] = saved
        else:
            created = dict(raw)
            created["id"] = sid or uuid.uuid4().hex
            created.setdefault("source", "user")
            created["created_at"] = models.now_iso()
            created["updated_at"] = models.now_iso()
            saved = config.normalize_snippet(created)
            items.append(saved)
        config.save_snippets(items)
        usage.record("snippet_save", saved["title"], saved["category"])
        return {"ok": True, "item": saved, "categories": config.snippet_categories(items)}

    @_atomic
    def snippet_delete(self, snippet_id: str) -> dict[str, Any]:
        items = config.load_snippets()
        target = next((i for i in items if i.get("id") == snippet_id), None)
        if target is None:
            raise ApiError("片段不存在", 404)
        config.save_snippets([i for i in items if i.get("id") != snippet_id])
        usage.record("snippet_delete", target.get("title"), target.get("category"))
        return {"ok": True}

    @_atomic
    def snippet_use(self, snippet_id: str) -> dict[str, Any]:
        items = config.load_snippets()
        target = next((i for i in items if i.get("id") == snippet_id), None)
        if target is None:
            raise ApiError("片段不存在", 404)
        target["usage_count"] = int(target.get("usage_count") or 0) + 1
        target["last_used"] = models.now_iso()
        config.save_snippets(items)
        usage.record("snippet_copy", target.get("title"), target.get("category"))
        return {"ok": True, "item": target}

    @_atomic
    def snippet_seed(self) -> dict[str, Any]:
        items = config.load_snippets()
        existing = {i.get("id") for i in items}
        added = [i for i in config.seed_snippets() if i.get("id") not in existing]
        if added:
            config.save_snippets(items + added)
        return {"ok": True, "added": len(added), "total": len(items) + len(added)}

    def snippet_export(self) -> dict[str, Any]:
        target = winutil.save_file(
            title="导出命令片段",
            default_name=f"zhss-snippets-{datetime.now().strftime('%Y%m%d')}.json",
            initial_dir=str(paths.DATA_DIR),
            filter_spec="JSON|*.json|所有文件|*.*",
        )
        if not target:
            return {"ok": False, "cancelled": True}
        bundle = {
            "schema": "zhss-snippets/v1",
            "exported_at": models.now_iso(),
            "items": config.load_snippets(),
        }
        Path(target).write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "path": target, "count": len(bundle["items"])}

    def snippet_import(self) -> dict[str, Any]:
        # Keep the blocking file picker outside _API_LOCK: the page's process
        # polling and close-intent long-poll must stay responsive while the
        # native dialog is open.
        source = winutil.pick_file(
            title="导入命令片段",
            initial_dir=str(paths.DATA_DIR),
            filter_spec="JSON|*.json|所有文件|*.*",
        )
        if not source:
            return {"ok": False, "cancelled": True}
        data = json.loads(Path(source).read_text(encoding="utf-8-sig"))
        raw_items = data.get("items") if isinstance(data, dict) else data
        if not isinstance(raw_items, list):
            raise ApiError("片段文件格式不正确")
        with _API_LOCK:
            items = config.load_snippets()
            existing = {i.get("id") for i in items}
            added = 0
            for raw in raw_items:
                if not isinstance(raw, dict):
                    continue
                item = config.normalize_snippet(raw)
                if item["id"] in existing:
                    continue
                items.append(item)
                existing.add(item["id"])
                added += 1
            config.save_snippets(items)
        return {"ok": True, "added": added, "total": len(items), "source": source}

    # ---------- file search ----------
    def files_status(self) -> dict[str, Any]:
        return filesearch.status()

    def files_search(self, query: dict[str, Any]) -> dict[str, Any]:
        return filesearch.search(str(query.get("q") or ""), int(query.get("limit") or 50))

    def files_reindex(self) -> dict[str, Any]:
        return filesearch.start_build()

    def files_everything_start(self) -> dict[str, Any]:
        return filesearch.start_everything()

    def files_open(self, body: dict[str, Any]) -> dict[str, Any]:
        target = str(body.get("path") or "").strip()
        if not target:
            raise ApiError("缺少文件路径")
        reveal = bool(body.get("reveal"))
        try:
            result = filesearch.open_path(target, reveal=reveal)
        except FileNotFoundError as exc:
            raise ApiError(str(exc), 404) from exc
        except PermissionError as exc:
            raise ApiError(str(exc), 403) from exc
        usage.record("file_reveal" if reveal else "file_open",
                     Path(target).name, str(Path(target).parent))
        return result

    # ---------- translate / codec ----------
    def translate_text(self, body: dict[str, Any]) -> dict[str, Any]:
        text = str(body.get("text") or "")
        source = str(body.get("from") or "auto")
        settings = config.load_settings()
        target = str(body.get("to") or (settings.get("translate") or {}).get("target") or "zh-CN")
        provider = str((settings.get("translate") or {}).get("provider") or "auto")
        try:
            result = translate.translate(text, source=source, target=target, provider=provider)
        except translate.TranslateError as exc:
            raise ApiError(str(exc), 502) from exc
        usage.record("translate", f"{source}→{target}",
                     f"{len(text)} 字 · {result.get('provider_label')}")
        return result

    def codec_hash(self, body: dict[str, Any]) -> dict[str, Any]:
        text = str(body.get("text") or "")
        if len(text.encode("utf-8", "replace")) > 2 * 1024 * 1024:
            raise ApiError("文本过大")
        allowed = {
            "md5": "md5", "sha1": "sha1", "sha256": "sha256", "sha512": "sha512",
            "sha3_256": "sha3_256", "sha3_512": "sha3_512",
            "blake2b": "blake2b", "blake2s": "blake2s",
        }
        requested = body.get("algos") or list(allowed)
        if not isinstance(requested, list):
            requested = list(allowed)
        hashes: dict[str, str] = {}
        raw = text.encode("utf-8")
        for name in requested:
            key = str(name or "").lower()
            if key in allowed:
                hashes[key] = hashlib.new(allowed[key], raw).hexdigest()
            elif key == "crc32":
                hashes["crc32"] = format(zlib.crc32(raw) & 0xFFFFFFFF, "08x")
        return {"ok": True, "hashes": hashes, "length": len(raw)}

    # ---------- usage / consent / summon ----------
    def usage_list(self, query: dict[str, Any]) -> dict[str, Any]:
        return usage.read(
            limit=int(query.get("limit") or 200),
            kind=str(query.get("kind") or ""),
            query=str(query.get("q") or ""),
        )

    def usage_clear(self) -> dict[str, Any]:
        removed = usage.clear()
        return {"ok": True, "removed": removed}

    def usage_export(self, body: dict[str, Any]) -> dict[str, Any]:
        fmt = "json" if str(body.get("format") or "").lower() == "json" else "csv"
        default_name = f"zhss-usage-{datetime.now().strftime('%Y%m%d')}." + fmt
        target = winutil.save_file(
            title="导出使用记录",
            default_name=default_name,
            initial_dir=str(paths.DATA_DIR),
            filter_spec="JSON|*.json|CSV|*.csv|所有文件|*.*",
        )
        if not target:
            return {"ok": False, "cancelled": True}
        count = usage.export(target, fmt)
        return {"ok": True, "path": target, "count": count}

    @_atomic
    def consent_accept(self, body: dict[str, Any]) -> dict[str, Any]:
        version = int(body.get("version") or config.CONSENT_VERSION)
        if version < config.CONSENT_VERSION:
            raise ApiError("授权声明版本过旧，请刷新页面后重试")
        current = config.load_settings()
        app = dict(current.get("app") or {})
        app["consent_version"] = config.CONSENT_VERSION
        app["consent_at"] = models.now_iso()
        current["app"] = app
        saved = config.save_settings(current)
        usage.record("consent", f"v{config.CONSENT_VERSION}", "已阅读并同意授权声明")
        return {
            "ok": True,
            "consent": {
                "required": False,
                "version": config.CONSENT_VERSION,
                "accepted_at": app["consent_at"],
            },
            "settings": saved,
        }

    def hotkey_status(self) -> dict[str, Any]:
        if self.ctx.hotkey is None:
            return {"ok": True, "supported": False, "enabled": False,
                    "registered": False, "tray": False, "combo": "", "error": "未启用"}
        return {"ok": True, **self.ctx.hotkey.status()}

    def summon(self) -> dict[str, Any]:
        fired = self.ctx.summon_event.wait(25)
        mode = self.ctx.summon_mode if fired else ""
        if fired:
            self.ctx.summon_event.clear()
        return {"ok": True, "summon": bool(fired), "mode": mode}

    # ---------- scan / import ----------
    def scan(self, body: dict[str, Any]) -> dict[str, Any]:
        root = body.get("path") or str(paths.TOOLS_DIR)
        result = scanner.scan_preview(root)

        existing_paths = {_norm_path_key(t.get("path")) for t in self._tools() if t.get("path")}
        preview = []
        for c in result.get("tools") or []:
            already_added = _norm_path_key(c.get("path")) in existing_paths
            preview.append({
                "key": c.get("key"),
                "name": c.get("name"),
                "path": c.get("path"),
                "type": c.get("type"),
                "run_mode": c.get("run_mode"),
                "runtime": c.get("runtime"),
                "description": c.get("description"),
                # New tools are selected by default; tools already in the
                # toolbox are marked and disabled so a re-scan is not confusing.
                "selected": not already_added,
                "already_added": already_added,
                "exists": c.get("exists"),
                "size": c.get("size"),
                "readme": c.get("readme"),
                "command_count": len(c.get("commands") or []),
                "summary": (c.get("tutorial") or {}).get("summary") or "",
                "top": c.get("top"),
                "category": c.get("category") or "",
                "admin_required": bool(c.get("admin_required")),
            })
        return {
            "ok": True,
            "root": result.get("root"),
            "external": not paths.is_inside_root(str(result.get("root") or root)),
            "tools": preview,
            "skipped": result.get("skipped"),
        }

    def import_tools(self, body: dict[str, Any]) -> dict[str, Any]:
        root = body.get("root") or str(paths.TOOLS_DIR)
        keys = body.get("keys") or []
        category = str(body.get("category") or "").strip()
        # Scanning walks the whole tools tree and can take seconds; keep it
        # outside the config lock and re-check duplicates inside the lock.
        result = scanner.scan_preview(root)
        candidates = {c.get("key"): c for c in result.get("tools") or []}
        imported = 0
        skipped = 0
        with _API_LOCK:
            tools = self._tools()
            existing_paths = {_norm_path_key(t.get("path")) for t in tools if t.get("path")}
            for key in keys:
                c = candidates.get(key)
                if not c:
                    skipped += 1
                    continue
                if _norm_path_key(c.get("path")) in existing_paths:
                    skipped += 1
                    continue
                cat = category or c.get("category") or ""
                tool = scanner.candidate_to_tool(c, cat)
                tools.append(tool)
                tutorial = scanner.candidate_to_tutorial(c)
                if tutorial.get("content") or tutorial.get("commands"):
                    tutorials.save(tool["id"], tutorial)
                existing_paths.add(_norm_path_key(tool["path"]))
                self._ensure_category(cat)
                imported += 1
            if imported:
                self._save_tools(tools)
        return {"ok": True, "imported": imported, "skipped": skipped}

    # ---------- categories ----------
    @_atomic
    def save_category(self, body: dict[str, Any]) -> dict[str, Any]:
        name = str(body.get("name") or "").strip()
        old = str(body.get("old") or "").strip()
        if not name:
            raise ApiError("分类名称不能为空")
        categories = config.load_categories()
        if old:
            if old not in categories:
                raise ApiError("原分类不存在")
            if name != old and name in categories:
                raise ApiError("分类名称已存在")
            categories = [name if c == old else c for c in categories]
            tools = self._tools()
            for t in tools:
                if (t.get("category") or "") == old:
                    t["category"] = name
                    t["updated_at"] = models.now_iso()
            self._save_tools(tools)
        else:
            if name in categories:
                raise ApiError("分类名称已存在")
            categories.append(name)
        config.save_categories(categories)
        return {"ok": True, "categories": config.load_categories()}

    @_atomic
    def delete_category(self, name: str) -> dict[str, Any]:
        categories = config.load_categories()
        if name not in categories:
            raise ApiError("分类不存在", 404)
        categories = [c for c in categories if c != name]
        tools = self._tools()
        for t in tools:
            if (t.get("category") or "") == name:
                t["category"] = ""
                t["updated_at"] = models.now_iso()
        self._save_tools(tools)
        config.save_categories(categories)
        return {"ok": True}

    @_atomic
    def reorder_categories(self, body: dict[str, Any]) -> dict[str, Any]:
        order = body.get("order") or []
        current = config.load_categories()
        clean: list[str] = []
        for name in order:
            name = str(name or "").strip()
            if name in current and name not in clean:
                clean.append(name)
        clean += [name for name in current if name not in clean]
        config.save_categories(clean)
        return {"ok": True, "categories": clean}

    # ---------- tutorials ----------
    def get_tutorial(self, tool_id: str) -> dict[str, Any]:
        tool, _ = self._find_tool(tool_id)
        return {"ok": True, "tutorial": tutorials.get(tool_id), "tool": models.public_tool(tool, demo=self.ctx.demo)}

    @_atomic
    def save_tutorial(self, tool_id: str, body: dict[str, Any]) -> dict[str, Any]:
        self._find_tool(tool_id)
        tutorial = tutorials.save(tool_id, body)
        return {"ok": True, "tutorial": tutorial}

    @_atomic
    def import_readme(self, tool_id: str, body: dict[str, Any]) -> dict[str, Any]:
        tool, _ = self._find_tool(tool_id)
        current = tutorials.get(tool_id)
        if current.get("content") and not bool(body.get("overwrite")):
            raise ApiError("该工具已有指南内容，覆盖前请确认", 409)
        result = tutorials.import_readme(tool)
        return {"ok": True, **result}

    @_atomic
    def tutorial_template(self, tool_id: str) -> dict[str, Any]:
        tool, _ = self._find_tool(tool_id)
        tutorial = tutorials.get(tool_id)
        tutorial["content"] = tutorials.template(tool)
        tutorial["source"] = "template"
        tutorial = tutorials.save(tool_id, tutorial)
        return {"ok": True, "tutorial": tutorial}

    # ---------- settings / runtime ----------
    @_atomic
    def save_settings(self, body: dict[str, Any]) -> dict[str, Any]:
        current = config.load_settings()
        merged = config.deep_merge(current, body or {})
        saved = config.save_settings(merged)
        runtime.refresh()
        before_app = current.get("app") or {}
        after_app = saved.get("app") or {}
        hotkey_keys = ("hotkey", "hotkey_enabled", "tray_resident")
        changed_hotkey = any(before_app.get(k) != after_app.get(k) for k in hotkey_keys)
        if changed_hotkey and self.ctx.hotkey is not None:
            self.ctx.hotkey.reload()
        before_fs = current.get("filesearch") or {}
        after_fs = saved.get("filesearch") or {}
        if (before_fs.get("roots") or []) != (after_fs.get("roots") or []) or \
                str(before_fs.get("scope") or "common") != str(after_fs.get("scope") or "common") or \
                str(before_fs.get("backend") or "everything") != str(after_fs.get("backend") or "everything"):
            filesearch.start_build()
        changed = [k for k in ("hotkey", "hotkey_enabled", "tray_resident",
                               "hardware_acceleration", "theme", "close_guard")
                   if before_app.get(k) != after_app.get(k)]
        if changed:
            usage.record("settings", ", ".join(changed), "app")
        theme = str(after_app.get("theme") or "system").lower()
        titlebar = winutil.set_titlebar_theme(paths.APP_TITLE, not winutil.theme_is_light(theme))
        return {"ok": True, "settings": saved, "titlebar": bool(titlebar)}

    def window_chrome(self) -> dict[str, Any]:
        return {"ok": True, "frameless": bool(self.ctx.frameless)}

    def sync_theme(self, body: dict[str, Any]) -> dict[str, Any]:
        value = str(body.get("theme") or "").strip().lower()
        if value not in {"light", "dark"}:
            raise ApiError("主题参数不正确")
        winutil.set_titlebar_theme(paths.APP_TITLE, value == "dark")
        return {"ok": True}

    def system_theme(self) -> dict[str, Any]:
        dark = not winutil.theme_is_light("system")
        return {"ok": True, "dark": dark, "theme": "dark" if dark else "light"}

    def window_ready(self, body: dict[str, Any]) -> dict[str, Any]:
        token = str(body.get("token") or "").strip()[:64]
        if token:
            self.ctx.window_ready_token = token
            self.ctx.window_ready_at = time.time()
        return {"ok": True}

    def window_action(self, body: dict[str, Any]) -> dict[str, Any]:
        action = str(body.get("action") or "").strip().lower()
        if action == "minimize":
            winutil.window_minimize(paths.APP_TITLE)
        elif action == "maximize":
            winutil.window_toggle_maximize(paths.APP_TITLE)
        elif action == "drag":
            winutil.start_window_drag(paths.APP_TITLE)
        elif action == "hide":
            # Close the app window but keep the local server + hotkey/tray
            # alive; the global shortcut reopens it.  Refuse if the tray icon
            # is not actually present, otherwise the app would become
            # invisible with no way to bring it back.
            status = self.ctx.hotkey.status() if self.ctx.hotkey is not None else {}
            if not status.get("tray"):
                raise ApiError("托盘图标不可用，无法最小化到托盘；请直接退出或检查系统托盘")
            log.info("hiding toolbox window to tray")
            self.ctx.hide_requested = True
            winutil.close_windows(paths.APP_TITLE)
            return {"ok": True, "hidden": True, "frameless": bool(self.ctx.frameless)}
        else:
            raise ApiError("未知窗口操作")
        return {"ok": True, "frameless": bool(self.ctx.frameless)}

    def check_runtime(self) -> dict[str, Any]:
        return {"ok": True, "runtime": runtime.detect_all(force=True)}

    # ---------- migration packaging ----------
    @_atomic
    def migrate_start(self) -> dict[str, Any]:
        proc = self.ctx.migrate_proc
        if proc is not None and proc.poll() is None:
            return {"ok": True, "running": True}
        python = runtime.python_path()
        if not python:
            raise ApiError("未找到 Python 运行时")
        script = paths.APP_ROOT / "App" / "scripts" / "make_migration.py"
        if not script.is_file():
            raise ApiError("找不到打包脚本 App\\scripts\\make_migration.py")
        paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
        try:
            (paths.DATA_DIR / "migration-last.json").unlink(missing_ok=True)
        except OSError:
            pass
        log_file = open(paths.DATA_DIR / "migration.log", "w", encoding="utf-8", errors="replace")
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            self.ctx.migrate_proc = subprocess.Popen(
                [str(python), str(script), "--auto"],
                cwd=str(paths.APP_ROOT),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                env=env,
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
        finally:
            log_file.close()
        self.ctx.migrate_started = time.time()
        return {"ok": True, "running": True}

    def migrate_status(self) -> dict[str, Any]:
        proc = self.ctx.migrate_proc
        running = bool(proc is not None and proc.poll() is None)
        code = None
        if proc is not None and not running:
            code = proc.returncode
        lines = storage.tail_lines(paths.DATA_DIR / "migration.log", 200)
        result: dict[str, Any] = {}
        try:
            result = json.loads((paths.DATA_DIR / "migration-last.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        progress = {}
        try:
            progress = json.loads((paths.DATA_DIR / "migration-progress.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        return {
            "ok": True,
            "running": running,
            "returncode": code,
            "lines": lines,
            "package": str(result.get("output") or ""),
            "count": int(result.get("count") or 0),
            "size": int(result.get("size") or 0),
            "warnings": result.get("warnings") or [],
            "progress": int(progress.get("percent") or (100 if code == 0 else 0)),
            "stage": str(progress.get("stage") or ""),
        }

    def migrate_reveal(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        try:
            result = json.loads((paths.DATA_DIR / "migration-last.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        package = str(result.get("output") or "")
        if not package:
            raise ApiError("还没有生成迁移包")
        p = Path(package)
        if not p.exists():
            raise ApiError("迁移包目录不存在")
        launcher.open_folder(p)
        return {"ok": True, "package": package}

    # ---------- restore initial state ----------
    def reset_preview(self) -> dict[str, Any]:
        from . import reset as reset_state
        return {"ok": True, **reset_state.preview()}

    @_atomic
    def save_baseline(self) -> dict[str, Any]:
        """Let the user snapshot the CURRENT toolbox as the reset baseline."""
        from . import reset as reset_state
        return {"ok": True, **reset_state.save_baseline()}

    def reset_apply(self, body: dict[str, Any]) -> dict[str, Any]:
        from . import reset as reset_state
        if not bool(body.get("confirm")):
            raise ApiError("请先确认恢复操作")
        try:
            result = reset_state.apply()
        except RuntimeError as exc:
            raise ApiError(str(exc), 409)
        return {"ok": True, **result}

    # ---------- dialogs ----------
    def dialog_file(self, body: dict[str, Any]) -> dict[str, Any]:
        p = winutil.pick_file(
            title=str(body.get("title") or "选择工具文件"),
            initial_dir=str(body.get("initial") or paths.TOOLS_DIR),
            filter_spec=str(body.get("filter") or "可执行文件|*.exe;*.jar;*.py;*.bat;*.cmd;*.ps1;*.vbs;*.lnk|所有文件|*.*"),
        )
        return {"ok": True, "path": p or ""}

    def dialog_folder(self, body: dict[str, Any]) -> dict[str, Any]:
        p = winutil.pick_folder(
            title=str(body.get("title") or "选择文件夹"),
            initial_dir=str(body.get("initial") or paths.APP_ROOT),
        )
        return {"ok": True, "path": p or ""}

    def dialog_save(self, body: dict[str, Any]) -> dict[str, Any]:
        p = winutil.save_file(
            title=str(body.get("title") or "保存文件"),
            default_name=str(body.get("default_name") or ""),
            initial_dir=str(body.get("initial") or paths.DATA_DIR),
            filter_spec=str(body.get("filter") or "JSON|*.json|所有文件|*.*"),
        )
        return {"ok": True, "path": p or ""}

    # ---------- export / import ----------
    def export_config(self, body: dict[str, Any]) -> dict[str, Any]:
        default_name = str(body.get("default_name") or f"zhss-toolbox-{datetime.now().strftime('%Y%m%d')}.json")
        target = winutil.save_file(
            title="导出智恒工具箱配置",
            default_name=default_name,
            initial_dir=str(paths.DATA_DIR),
            filter_spec="JSON|*.json|所有文件|*.*",
        )
        if not target:
            return {"ok": False, "cancelled": True}
        bundle = {
            "schema": "zhss-toolbox/v1",
            "app": config.app_info(),
            "exported_at": models.now_iso(),
            "categories": config.load_categories(),
            "tools": config.load_tools(),
            "tutorials": config.load_tutorials(),
            "snippets": config.load_snippets(),
            "settings": config.load_settings(),
        }
        Path(target).write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "path": target}

    def import_config(self, body: dict[str, Any]) -> dict[str, Any]:
        source = winutil.pick_file(
            title="导入智恒工具箱配置",
            initial_dir=str(paths.DATA_DIR),
            filter_spec="JSON|*.json|所有文件|*.*",
        )
        if not source:
            return {"ok": False, "cancelled": True}
        data = json.loads(Path(source).read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ApiError("配置文件格式不正确")
        with _API_LOCK:
            categories = config.load_categories()
            for c in data.get("categories") or []:
                if isinstance(c, str) and c not in categories:
                    categories.append(c)
            tools = self._tools()
            existing_names = {t.get("name", "").lower() for t in tools}
            # URL tools have an empty path; treating "" as a duplicate would drop
            # every web tool after the first one.
            existing_paths = {t.get("path") for t in tools if t.get("path")}
            tutorial_items = config.load_tutorials()
            imported = 0
            id_map: dict[str, str] = {}
            for raw in data.get("tools") or []:
                if not isinstance(raw, dict):
                    continue
                tool = models.normalize_tool(raw)
                path = tool.get("path") or ""
                if tool.get("name", "").lower() in existing_names or (path and path in existing_paths):
                    continue
                old_id = str(raw.get("id") or "")
                tool["id"] = uuid.uuid4().hex
                if old_id:
                    id_map[old_id] = tool["id"]
                tools.append(tool)
                existing_names.add(tool["name"].lower())
                if path:
                    existing_paths.add(path)
                imported += 1
            for old_id, new_id in id_map.items():
                t = (data.get("tutorials") or {}).get(old_id)
                if isinstance(t, dict):
                    tutorial_items[new_id] = models.normalize_tutorial(t)
            config.save_categories(categories)
            self._save_tools(tools)
            config.save_tutorials(tutorial_items)
            incoming_snippets = data.get("snippets")
            if isinstance(incoming_snippets, list):
                snippets = config.load_snippets()
                existing_ids = {s.get("id") for s in snippets}
                for raw in incoming_snippets:
                    if not isinstance(raw, dict):
                        continue
                    item = config.normalize_snippet(raw)
                    if item["id"] not in existing_ids:
                        snippets.append(item)
                        existing_ids.add(item["id"])
                config.save_snippets(snippets)
            incoming_settings = data.get("settings")
            if isinstance(incoming_settings, dict):
                config.save_settings(config.deep_merge(config.load_settings(), incoming_settings))
            runtime.refresh()
        return {"ok": True, "imported": imported, "source": source}

    # ---------- logs / processes / misc ----------
    def logs(self, query: dict[str, Any]) -> dict[str, Any]:
        try:
            lines = int(query.get("lines") or 200)
        except (TypeError, ValueError):
            lines = 200
        return {"ok": True, "lines": storage.tail_lines(paths.LOG_DIR / "app.log", max(20, min(lines, 2000)))}

    def open_log(self) -> dict[str, Any]:
        log_file = paths.LOG_DIR / "app.log"
        if log_file.exists():
            launcher.reveal(log_file)
        else:
            launcher.open_folder(paths.LOG_DIR)
        return {"ok": True}

    def close_intent(self) -> dict[str, Any]:
        if self.ctx.close_intent.wait(timeout=20):
            self.ctx.close_intent.clear()
            return {"ok": True, "close": True}
        return {"ok": True, "close": False}

    def restart_app(self) -> dict[str, Any]:
        """Restart the whole toolbox via the battle-tested restart.vbs flow
        (kills this instance, closes the toolbox window, relaunches)."""
        script = paths.SCRIPTS_DIR / "restart.vbs"
        if not script.is_file():
            raise ApiError("找不到 App\\scripts\\restart.vbs")
        if callable(self.ctx.prepare_restart):
            try:
                self.ctx.prepare_restart()
            except Exception:
                log.exception("prepare_restart failed")
        subprocess.Popen(
            ["wscript.exe", str(script)],
            cwd=str(paths.APP_ROOT),
            creationflags=0x08000000 if os.name == "nt" else 0,
            shell=False,
        )
        return {"ok": True}

    def quit(self) -> dict[str, Any]:
        log.info("quit requested via API")
        self.ctx.quitting = True
        # Close the window explicitly; otherwise it would be left showing a
        # dead local server.  The timer must be non-daemon: the HTTP handler
        # thread is daemon, and a daemon timer dies with the interpreter before
        # shutdown can kill the native WebView2 helper.
        winutil.close_windows(paths.APP_TITLE)
        timer = threading.Timer(0.25, self.ctx.shutdown)
        timer.daemon = False
        timer.start()
        return {"ok": True}

    def ping(self) -> dict[str, Any]:
        return {"ok": True, "app": paths.APP_NAME, "pid": os.getpid()}

    def handle(self, method: str, path: str, query: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        try:
            if method == "GET":
                if path == "/api/state":
                    return self.state()
                if path == "/api/processes":
                    return {"ok": True, "processes": processes.registry.list()}
                if path == "/api/runtime":
                    return {"ok": True, "runtime": runtime.detect_all()}
                if path == "/api/logs":
                    return self.logs(query)
                if path == "/api/migrate/status":
                    return self.migrate_status()
                if path == "/api/reset/preview":
                    return self.reset_preview()
                if path == "/api/window/chrome":
                    return self.window_chrome()
                if path == "/api/close-intent":
                    return self.close_intent()
                if path == "/api/ping":
                    return self.ping()
                if path == "/api/snippets":
                    return self.snippets_list()
                if path == "/api/files/status":
                    return self.files_status()
                if path == "/api/files/search":
                    return self.files_search(query)
                if path == "/api/usage":
                    return self.usage_list(query)
                if path == "/api/hotkey/status":
                    return self.hotkey_status()
                if path == "/api/summon":
                    return self.summon()
                m = re.match(r"^/api/tutorials/([a-zA-Z0-9_-]+)$", path)
                if m:
                    return self.get_tutorial(m.group(1))
                raise ApiError("接口不存在", 404)
            if method == "POST":
                if path == "/api/tools":
                    return self.save_tool(body)
                m = re.match(r"^/api/tools/([a-zA-Z0-9_-]+)/(run|stop|favorite|reveal|duplicate|terminal|relocate|clear-recent)$", path)
                if m:
                    tool_id, action = m.group(1), m.group(2)
                    if action == "run":
                        return self.run_tool(tool_id, body)
                    if action == "stop":
                        return self.stop_tool(tool_id)
                    if action == "favorite":
                        return self.favorite_tool(tool_id)
                    if action == "reveal":
                        return self.reveal_tool(tool_id)
                    if action == "duplicate":
                        return self.duplicate_tool(tool_id)
                    if action == "terminal":
                        return self.open_terminal(tool_id, body)
                    if action == "relocate":
                        return self.relocate_tool(tool_id, body)
                    if action == "clear-recent":
                        return self.clear_recent(tool_id)
                m = re.match(r"^/api/tutorials/([a-zA-Z0-9_-]+)/(import-readme|template)$", path)
                if m:
                    if m.group(2) == "import-readme":
                        return self.import_readme(m.group(1), body)
                    return self.tutorial_template(m.group(1))
                m = re.match(r"^/api/tutorials/([a-zA-Z0-9_-]+)$", path)
                if m:
                    return self.save_tutorial(m.group(1), body)
                if path == "/api/snippets":
                    return self.snippet_save(body)
                if path == "/api/snippets/seed":
                    return self.snippet_seed()
                if path == "/api/snippets/export":
                    return self.snippet_export()
                if path == "/api/snippets/import":
                    return self.snippet_import()
                m = re.match(r"^/api/snippets/([a-zA-Z0-9_-]+)/use$", path)
                if m:
                    return self.snippet_use(m.group(1))
                if path == "/api/files/reindex":
                    return self.files_reindex()
                if path == "/api/files/everything/start":
                    return self.files_everything_start()
                if path == "/api/files/open":
                    return self.files_open(body)
                if path == "/api/translate":
                    return self.translate_text(body)
                if path == "/api/codec/hash":
                    return self.codec_hash(body)
                if path == "/api/usage/clear":
                    return self.usage_clear()
                if path == "/api/usage/export":
                    return self.usage_export(body)
                if path == "/api/consent":
                    return self.consent_accept(body)
                if path == "/api/scan":
                    return self.scan(body)
                if path == "/api/import":
                    return self.import_tools(body)
                if path == "/api/categories":
                    return self.save_category(body)
                if path == "/api/categories/reorder":
                    return self.reorder_categories(body)
                if path == "/api/settings":
                    return self.save_settings(body)
                if path == "/api/runtime/check":
                    return self.check_runtime()
                if path == "/api/dialog/file":
                    return self.dialog_file(body)
                if path == "/api/dialog/folder":
                    return self.dialog_folder(body)
                if path == "/api/dialog/save":
                    return self.dialog_save(body)
                if path == "/api/export":
                    return self.export_config(body)
                if path == "/api/import-config":
                    return self.import_config(body)
                if path == "/api/open-log":
                    return self.open_log()
                if path == "/api/migrate/start":
                    return self.migrate_start()
                if path == "/api/migrate/reveal":
                    return self.migrate_reveal()
                if path == "/api/reset":
                    return self.reset_apply(body)
                if path == "/api/baseline":
                    return self.save_baseline()
                if path == "/api/theme/sync":
                    return self.sync_theme(body)
                if path == "/api/system-theme":
                    return self.system_theme()
                if path == "/api/window/action":
                    return self.window_action(body)
                if path == "/api/window/ready":
                    return self.window_ready(body)
                if path == "/api/quit":
                    return self.quit()
                if path == "/api/restart":
                    return self.restart_app()
                raise ApiError("接口不存在", 404)
            if method == "DELETE":
                m = re.match(r"^/api/tools/([a-zA-Z0-9_-]+)$", path)
                if m:
                    return self.delete_tool(m.group(1))
                m = re.match(r"^/api/snippets/([a-zA-Z0-9_-]+)$", path)
                if m:
                    return self.snippet_delete(m.group(1))
                m = re.match(r"^/api/categories/(.+)$", path)
                if m:
                    # app.py already URL-unquoted `path`; do not decode twice,
                    # or a category name containing "%XX" would be corrupted.
                    return self.delete_category(m.group(1))
                raise ApiError("接口不存在", 404)
            raise ApiError("不支持的请求方法", 405)
        except ApiError:
            raise
        except Exception as exc:
            log.error("API error %s %s: %s\n%s", method, path, exc, traceback.format_exc())
            raise ApiError(f"操作失败：{exc}", 500)
