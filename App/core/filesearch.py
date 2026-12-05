from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import config, launcher, paths, storage, winutil

INDEX_FILE = paths.DATA_DIR / "file-index.json"
EVERYTHING_DIR = paths.TOOLS_DIR / "ops" / "everything"
EVERYTHING_ES = EVERYTHING_DIR / "es.exe"
EVERYTHING_EXE = EVERYTHING_DIR / "Everything.exe"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
MAX_ENTRIES = 300000
MAX_SECONDS = 45.0
ALL_SECONDS = 180.0
MAX_DEPTH = 28

SKIP_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv",
    "appdata", "$recycle.bin", "system volume information", "windows",
    "programdata", "program files", "program files (x86)", "recovery",
    "perflogs", "msocache", "config.msi", "$windows.~bt", "$windows.~ws",
    "windows.old", "$el.cache", ".cache", ".npm", ".gradle", ".m2",
    "site-packages",
}

# Common mojibake artifacts when UTF-8 bytes were interpreted as GBK/Latin-1.
_MOJIBAKE_MARKERS = (
    "锟斤拷", "烫烫", "ï¿½", "Ã", "Â", "å", "ä", "é", "æ", "ç",
    "鍦", "锛", "鐨", "銆", "瀹", "鏂", "浠", "涓", "璇", "鏌", "鍒",
)

_lock = threading.RLock()
_state: dict[str, Any] = {
    "loaded": False,
    "building": False,
    "built_at": "",
    "entries": 0,
    "truncated": False,
    "error": "",
    "roots": [],
}
_entries: list[dict[str, Any]] = []
_build_thread: threading.Thread | None = None
_es_cache: dict[str, Any] = {"at": 0.0, "version": "", "error": ""}
_auto_start_at = 0.0


def preferred_backend() -> str:
    fs = config.load_settings().get("filesearch") or {}
    return "everything" if str(fs.get("backend") or "everything").lower() == "everything" else "local"


def _es_path() -> Path | None:
    fs = config.load_settings().get("filesearch") or {}
    raw = str(fs.get("everything_path") or "").strip()
    path = Path(paths.expand_vars(raw)) if raw else EVERYTHING_ES
    if not path.is_absolute():
        path = paths.APP_ROOT / path
    return path if path.is_file() else None


def _es_version(force: bool = False) -> tuple[str, str]:
    """Return (version, error).  Everything must already be running."""
    now = time.time()
    with _lock:
        if not force and now - float(_es_cache.get("at") or 0) < 5.0:
            return str(_es_cache.get("version") or ""), str(_es_cache.get("error") or "")
    es = _es_path()
    if not es:
        result = ("", "未找到 es.exe")
    else:
        try:
            proc = subprocess.run(
                [str(es), "-get-everything-version"],
                capture_output=True, timeout=4, creationflags=CREATE_NO_WINDOW,
            )
            out = (proc.stdout or b"").decode("utf-8", "replace").strip()
            err = (proc.stderr or b"").decode("gbk", "replace").strip()
            if proc.returncode == 0 and out:
                result = (out.splitlines()[0].strip(), "")
            else:
                result = ("", (err or f"es.exe 返回 {proc.returncode}")[:200])
        except Exception as exc:
            result = ("", f"{type(exc).__name__}: {exc}"[:200])
    with _lock:
        _es_cache.update({"at": now, "version": result[0], "error": result[1]})
    return result


def backend() -> str:
    if preferred_backend() != "everything":
        return "local"
    version, _ = _es_version()
    return "everything" if version else "local"


def _es_query(query: str, limit: int, path_mode: bool) -> list[dict[str, Any]] | None:
    """Run one es.exe query; path_mode adds -p (full-path match)."""
    es = _es_path()
    if not es:
        return None
    fd, tmp_name = tempfile.mkstemp(prefix="zhss-es-", suffix=".txt")
    os.close(fd)
    tmp = Path(tmp_name)
    args = [str(es), "-n", str(limit)]
    if path_mode:
        args.append("-p")
    args.extend([query, "-export-txt", str(tmp), "-no-header", "-utf8-bom"])
    try:
        proc = subprocess.run(
            args, capture_output=True, timeout=12,
            creationflags=CREATE_NO_WINDOW, shell=False,
        )
        if proc.returncode != 0:
            return None
        text = tmp.read_bytes().decode("utf-8-sig", "replace")
        items: list[dict[str, Any]] = []
        for line in text.splitlines():
            raw_path = line.strip()
            if not raw_path:
                continue
            target = Path(raw_path)
            try:
                stat = target.stat()
            except OSError:
                continue
            raw_name = _safe_text(target.name)
            path_text = _safe_text(str(target))
            display_name = _repair_text(raw_name)
            display_path = _repair_text(path_text)
            items.append({
                "path": path_text,
                "raw_path": path_text,
                "name": display_name,
                "raw_name": raw_name,
                "display_path": display_path,
                "repaired": display_name != raw_name or display_path != path_text,
                "dir": bool(target.is_dir()),
                "size": int(getattr(stat, "st_size", 0) or 0),
                "mtime": int(getattr(stat, "st_mtime", 0) or 0),
                "score": 100,
            })
            if len(items) >= limit:
                break
        return items
    except Exception:
        return None
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _everything_score(item: dict[str, Any], query: str) -> int:
    name = str(item.get("name") or "").casefold()
    path = str(item.get("display_path") or item.get("path") or "").casefold()
    q = query.casefold()
    terms = [t for t in q.split() if t]
    if not terms:
        return 0
    if name == q:
        return 100
    if name.startswith(q):
        return 90
    if all(t in name for t in terms) and name.startswith(terms[0]):
        return 80
    if all(t in name for t in terms):
        return 60
    if all(t in path for t in terms):
        return 20
    return 0


def _everything_search(query: str, limit: int) -> list[dict[str, Any]] | None:
    """Query Everything by filename first, then path matches as fallback.

    A plain `-p` search for a folder name (e.g. 智恒工具箱) returns every child
    of that folder and hides the folder/shortcut itself.  Filename matches are
    therefore queried first and rank above path-only matches.
    """
    items = _es_query(query, limit, path_mode=False)
    if items is None:
        return None
    merged: dict[str, dict[str, Any]] = {}
    for item in items:
        merged[str(item.get("path") or "")] = item
    # Only fall back to full-path matching when the filename search found
    # nothing, or the user explicitly typed a path separator.  Otherwise a
    # folder-name query would list every child of that folder as noise.
    need_path = not merged or "\\" in query or "/" in query
    if need_path:
        extra = _es_query(query, limit, path_mode=True)
        if extra is None and not merged:
            return None
        for item in extra or []:
            key = str(item.get("path") or "")
            if key and key not in merged:
                merged[key] = item
            if len(merged) >= limit * 3:
                break
    ordered = list(merged.values())
    for item in ordered:
        item["score"] = _everything_score(item, query)
    ordered.sort(key=lambda i: (
        -int(i.get("score") or 0),
        0 if i.get("dir") else 1,
        str(i.get("name") or "").casefold(),
        str(i.get("path") or "").casefold(),
    ))
    return ordered[:limit]


def start_everything() -> dict[str, Any]:
    if os.name != "nt":
        return status()
    exe = EVERYTHING_EXE
    if not exe.is_file():
        return status()
    # -minimized keeps Everything in the tray: starting it from a search must
    # not steal focus or drop a full window over the toolbox.
    winutil.shell_execute(str(exe), "-minimized", str(exe.parent), show=2)
    time.sleep(1.5)
    _es_version(force=True)
    return status()


def default_roots() -> list[str]:
    home = Path.home()
    candidates = [
        home / "Desktop",
        home / "Downloads",
        home / "Documents",
        paths.TOOLS_DIR,
    ]
    out: list[str] = []
    for p in candidates:
        try:
            if p.is_dir():
                out.append(str(p.resolve()))
        except OSError:
            continue
    return out


def _fixed_drives() -> list[str]:
    if os.name != "nt":
        return [str(Path.home())]
    roots: list[str] = []
    try:
        # GetLogicalDrives avoids probing disconnected network mappings one
        # letter at a time.  GetDriveTypeW: 3 = DRIVE_FIXED.
        import ctypes
        kernel32 = ctypes.windll.kernel32
        mask = int(kernel32.GetLogicalDrives())
        for i in range(26):
            if not (mask & (1 << i)):
                continue
            root = f"{chr(65 + i)}:\\"
            try:
                if int(kernel32.GetDriveTypeW(root)) == 3:
                    roots.append(root)
            except Exception:
                continue
    except Exception:
        roots = []
    if not roots:
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            root = f"{letter}:\\"
            try:
                if Path(root).exists():
                    roots.append(root)
            except OSError:
                continue
    return roots


def configured_roots() -> list[str]:
    settings = config.load_settings()
    fs = settings.get("filesearch") or {}
    if str(fs.get("scope") or "common").lower() == "all":
        return _fixed_drives()
    raw_roots = fs.get("roots") or []
    out: list[str] = []
    for raw in raw_roots if isinstance(raw_roots, list) else []:
        text = paths.expand_vars(str(raw or "")).strip()
        if not text:
            continue
        try:
            p = Path(text).expanduser().resolve()
        except OSError:
            continue
        if p.is_dir() and str(p) not in out:
            out.append(str(p))
    if out:
        return out
    return default_roots()


def _safe_text(value: str) -> str:
    """Drop unpaired surrogates so JSON/UTF-8 responses never fail."""
    return str(value or "").encode("utf-8", "replace").decode("utf-8")


def _mojibake_score(value: str) -> int:
    text = str(value or "")
    score = text.count("\ufffd") * 8
    for marker in _MOJIBAKE_MARKERS:
        score += text.count(marker) * 2
    return score


def _cjk_count(value: str) -> int:
    return sum(1 for ch in str(value or "") if "\u4e00" <= ch <= "\u9fff")


def _repair_text(value: str) -> str:
    """Best-effort display repair for UTF-8-as-GBK/Latin-1 file names.

    The on-disk name is never changed; only the display/search copy is fixed.
    Irreversible replacement characters (e.g. 锟斤拷) stay as-is.
    """
    text = _safe_text(value)
    if not text or _mojibake_score(text) == 0:
        return text
    best = text
    best_score = _mojibake_score(text)
    best_cjk = _cjk_count(text)
    for encoding in ("gbk", "latin-1", "cp1252"):
        try:
            candidate = text.encode(encoding).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        candidate = _safe_text(candidate)
        score = _mojibake_score(candidate)
        cjk = _cjk_count(candidate)
        if score < best_score and cjk >= best_cjk:
            best, best_score, best_cjk = candidate, score, cjk
    return best


def _index_stale(data: dict[str, Any], roots: list[str]) -> bool:
    if list(data.get("roots") or []) != roots:
        return True
    try:
        built = datetime.fromisoformat(str(data.get("built_at") or ""))
    except ValueError:
        return True
    hours = float((config.load_settings().get("filesearch") or {}).get("auto_refresh_hours") or 6)
    return datetime.now() - built > timedelta(hours=max(1.0, hours))


def _load_index(force: bool = False) -> None:
    global _entries
    with _lock:
        if _state["loaded"] and not force:
            return
        _state["loaded"] = True
        roots = configured_roots()
        _state["roots"] = roots
        try:
            data = storage.load_json(INDEX_FILE, {})
        except Exception:
            data = {}
        items = data.get("entries") if isinstance(data, dict) else None
        if isinstance(items, list) and items:
            # A stale index is still useful: show its results immediately and
            # refresh in the background instead of blocking the first search.
            _entries = [i for i in items if isinstance(i, dict) and i.get("p")]
            _state["built_at"] = str(data.get("built_at") or "")
            _state["entries"] = len(_entries)
            _state["truncated"] = bool(data.get("truncated"))
            _state["error"] = ""
            if _index_stale(data, roots) and preferred_backend() == "local":
                start_build()
            return
        _entries = []
        _state["entries"] = 0
        if preferred_backend() == "local":
            start_build()
        else:
            # The user chose Everything: never silently crawl every disk
            # because Everything happens to be stopped.  An old local index
            # (handled above) remains usable as a fallback.
            _state["error"] = "Everything 未运行"


def _scan(roots: list[str], max_entries: int,
          max_seconds: float = MAX_SECONDS) -> tuple[list[dict[str, Any]], bool]:
    entries: list[dict[str, Any]] = []
    truncated = False
    deadline = time.time() + max_seconds
    visited_dirs: set[str] = set()
    seen_files: set[str] = set()
    # When a configured root contains the toolbox folder (the common case:
    # the toolbox lives on the Desktop), do not crawl its private runtime /
    # app / logs / data / config directories.  The user-facing tools folder is
    # still indexed (and also reachable through its explicit root).
    toolbox_skip = {
        os.path.normcase(os.path.abspath(str(paths.APP_ROOT / name)))
        for name in ("runtime", "App", "logs", "data", "config")
    }

    def _key(value: str) -> str:
        return os.path.normcase(os.path.abspath(value))

    for root in roots:
        if truncated:
            break
        stack: list[tuple[str, int]] = [(root, 0)]
        while stack:
            if len(entries) >= max_entries or time.time() > deadline:
                truncated = True
                break
            current, depth = stack.pop()
            current_key = _key(current)
            if current_key in visited_dirs:
                # Overlapping roots (e.g. Desktop + Desktop\toolbox\tools)
                # must not produce duplicate results or duplicate work.
                continue
            visited_dirs.add(current_key)
            try:
                with os.scandir(current) as it:
                    for entry in it:
                        if len(entries) >= max_entries or time.time() > deadline:
                            truncated = True
                            break
                        name = _safe_text(entry.name)
                        if not name or name.startswith("."):
                            continue
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                low = name.lower()
                                if low in SKIP_DIRS:
                                    continue
                                child_key = _key(entry.path)
                                if child_key in toolbox_skip:
                                    continue
                                if depth < MAX_DEPTH:
                                    stack.append((entry.path, depth + 1))
                                continue
                            if not entry.is_file(follow_symlinks=False):
                                continue
                            file_key = _key(entry.path)
                            if file_key in seen_files:
                                continue
                            stat = entry.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        seen_files.add(file_key)
                        raw_path = _safe_text(entry.path)
                        display_name = _repair_text(name)
                        display_path = _repair_text(raw_path)
                        entries.append({
                            "p": raw_path,
                            "n": name,
                            "dn": display_name if display_name != name else "",
                            "dp": display_path if display_path != raw_path else "",
                            "s": int(getattr(stat, "st_size", 0) or 0),
                            "m": int(getattr(stat, "st_mtime", 0) or 0),
                            "d": 0,
                        })
            except OSError:
                continue
    return entries, truncated


def _build_worker(roots: list[str], max_entries: int, scope: str = "common") -> None:
    global _entries
    started = time.time()
    max_seconds = ALL_SECONDS if scope == "all" else MAX_SECONDS
    try:
        entries, truncated = _scan(roots, max_entries, max_seconds)
        data = {
            "version": 1,
            "built_at": datetime.now().isoformat(timespec="seconds"),
            "scope": scope,
            "roots": roots,
            "truncated": truncated,
            "entries": entries,
        }
        INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = INDEX_FILE.with_name(INDEX_FILE.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")),
                       encoding="utf-8")
        os.replace(tmp, INDEX_FILE)
        with _lock:
            _entries = entries
            _state.update({
                "loaded": True,
                "building": False,
                "built_at": data["built_at"],
                "entries": len(entries),
                "truncated": truncated,
                "error": "",
                "roots": roots,
            })
    except Exception as exc:
        with _lock:
            _state.update({"building": False, "error": str(exc)[:200]})
    finally:
        if time.time() - started > max_seconds:
            with _lock:
                _state["truncated"] = True


def _status_locked() -> dict[str, Any]:
    fs = config.load_settings().get("filesearch") or {}
    preferred = preferred_backend()
    version, es_error = _es_version() if preferred == "everything" else ("", "")
    active = "everything" if preferred == "everything" and version else "local"
    return {
        "ok": True,
        "building": _state["building"] if active == "local" else False,
        "built_at": _state["built_at"] if active == "local" else "",
        "entries": _state["entries"] if active == "local" else 0,
        "truncated": _state["truncated"] if active == "local" else False,
        "error": _state["error"] if active == "local" else es_error,
        "backend": active,
        "preferred_backend": preferred,
        "everything_ready": bool(version),
        "everything_version": version,
        "everything_error": es_error,
        "es_path": str(_es_path() or ""),
        "scope": str(fs.get("scope") or "common"),
        "roots": list(_fixed_drives() if active == "everything" else _state["roots"]),
        "default_roots": default_roots(),
    }


def start_build(force: bool = True) -> dict[str, Any]:
    global _build_thread
    with _lock:
        preferred = preferred_backend()
        if preferred == "everything":
            # Everything owns the index; never crawl disks in this mode.
            # The UI starts Everything itself and shows its status instead.
            return _status_locked()
        if _state["building"] and _build_thread and _build_thread.is_alive():
            return _status_locked()
        roots = configured_roots()
        max_entries = int((config.load_settings().get("filesearch") or {}).get("max_entries")
                          or MAX_ENTRIES)
        max_entries = max(1000, min(300000, max_entries))
        scope = str((config.load_settings().get("filesearch") or {}).get("scope") or "common")
        _state.update({
            "building": True,
            "error": "",
            "roots": roots,
            "entries": len(_entries),
        })
        _build_thread = threading.Thread(
            target=_build_worker, args=(roots, max_entries, scope),
            name="zhss-file-index", daemon=True)
        _build_thread.start()
    return _status_locked()


def status() -> dict[str, Any]:
    with _lock:
        st = _status_locked()
    if st.get("backend") == "everything":
        return st
    _load_index()
    with _lock:
        return _status_locked()


def light_status() -> dict[str, Any]:
    """State-page status without parsing the (potentially large) index."""
    with _lock:
        return _status_locked()


def _score(entry: dict[str, Any], terms: list[str], raw: str) -> int:
    name = str(entry.get("n") or "").lower()
    display_name = str(entry.get("dn") or "").lower()
    hay = "\n".join([
        name, display_name,
        str(entry.get("p") or "").lower(),
        str(entry.get("dp") or "").lower(),
    ])
    if not all(term in hay for term in terms):
        return 0
    if raw in (name, display_name):
        return 100
    if name.startswith(raw) or display_name.startswith(raw):
        return 80
    if raw in name or raw in display_name:
        return 60
    if all(term in name for term in terms) or all(term in display_name for term in terms):
        return 40
    return 20


def search(query: str, limit: int = 50) -> dict[str, Any]:
    global _auto_start_at
    raw = str(query or "").strip().lower()
    limit = max(1, min(200, int(limit or 50)))
    st = status()
    if not raw:
        return {"ok": True, "items": [], "total": 0, "status": st}
    if (st.get("preferred_backend") == "everything"
            and st.get("backend") != "everything"
            and time.time() - _auto_start_at > 60.0):
        # The user explicitly chose Everything; a search is a clear signal to
        # bring it up once instead of silently degrading to the stale index.
        _auto_start_at = time.time()
        start_everything()
        st = status()
    if st.get("backend") == "everything":
        everything_items = _everything_search(str(query or "").strip(), limit)
        if everything_items is not None:
            return {"ok": True, "items": everything_items,
                    "total": len(everything_items), "status": st}
        # Everything stopped/failed mid-search: refresh and fall back locally.
        st = status()
    _load_index()
    terms = [t for t in raw.split() if t]
    with _lock:
        snapshot = list(_entries)
    hits = []
    for entry in snapshot:
        score = _score(entry, terms, raw)
        if score:
            hits.append((score, entry))
            if len(hits) > limit * 8:
                # Keep the heap bounded on huge indexes; the final sort still
                # picks the best matches.
                hits = sorted(hits, key=lambda x: -x[0])[:limit * 4]
    hits.sort(key=lambda x: (-x[0], -int(x[1].get("m") or 0), str(x[1].get("n") or "").lower()))
    items = []
    for score, entry in hits[:limit]:
        raw_path = str(entry.get("p") or "")
        raw_name = str(entry.get("n") or "")
        display_name = str(entry.get("dn") or raw_name)
        display_path = str(entry.get("dp") or raw_path)
        items.append({
            # path/raw_path are always the real on-disk values used for open
            # and reveal; name/display_path are the repaired display copies.
            "path": raw_path,
            "raw_path": raw_path,
            "name": display_name,
            "raw_name": raw_name,
            "display_path": display_path,
            "repaired": display_name != raw_name or display_path != raw_path,
            "dir": bool(entry.get("d")),
            "size": int(entry.get("s") or 0),
            "mtime": int(entry.get("m") or 0),
            "score": score,
        })
    return {"ok": True, "items": items, "total": len(hits), "status": st}


def _inside_roots(target: Path, roots: list[str]) -> bool:
    try:
        resolved = target.resolve()
    except OSError:
        return False
    for root in roots:
        try:
            root_path = Path(root).resolve()
            if resolved == root_path:
                return True
            if os.name == "nt":
                if os.path.normcase(str(resolved)).startswith(
                        os.path.normcase(str(root_path)) + os.sep):
                    return True
            elif resolved.is_relative_to(root_path):  # Python 3.9+
                return True
        except (OSError, ValueError):
            continue
    return False


def open_path(path: str, reveal: bool = False) -> dict[str, Any]:
    target = Path(str(path or "")).expanduser()
    if not target.exists():
        raise FileNotFoundError(f"文件不存在：{target}")
    roots = configured_roots()
    if preferred_backend() == "everything":
        # Everything indexes the whole fixed disks; allow opening any returned
        # path on those disks, not just the local-index roots.
        roots = list(dict.fromkeys(roots + _fixed_drives()))
    if not _inside_roots(target, roots):
        raise PermissionError("只能打开文件搜索目录中的文件")
    if reveal:
        launcher.reveal(target)
        return {"ok": True, "action": "reveal", "path": str(target)}
    if target.is_dir():
        launcher.open_folder(target)
        return {"ok": True, "action": "open_folder", "path": str(target)}
    if os.name == "nt":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif os.name == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return {"ok": True, "action": "open", "path": str(target)}
