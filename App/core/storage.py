from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import paths

log = logging.getLogger("zhss.storage")
_io_lock = threading.RLock()

# Rapid trivial writes (view/sort toggles, every tool run) must not churn the
# whole rotation: skip a backup when the content is already captured, or when
# one was written less than this many seconds ago.
_BACKUP_MIN_INTERVAL = 60.0


def load_json(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception as exc:
        # Never silently treat a corrupt config as "empty": quarantine the
        # broken file first so the next save cannot destroy the only copy.
        log.warning("cannot read %s: %s", path, exc)
        try:
            paths.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            quarantine = paths.BACKUP_DIR / f"{path.stem}.corrupt-{stamp}{path.suffix}"
            shutil.copy2(path, quarantine)
            log.warning("corrupt config quarantined: %s", quarantine)
        except Exception:
            pass
        return default


def _backup(path: Path) -> None:
    if not path.exists():
        return
    try:
        paths.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        backups = sorted(paths.BACKUP_DIR.glob(f"{path.stem}.*{path.suffix}.bak"))
        if backups:
            latest = backups[-1]
            try:
                if latest.read_bytes() == path.read_bytes():
                    return  # content already captured by this backup
            except OSError:
                pass
            try:
                if time.time() - latest.stat().st_mtime < _BACKUP_MIN_INTERVAL:
                    return  # throttle bursts of trivial writes
            except OSError:
                pass
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = paths.BACKUP_DIR / f"{path.stem}.{stamp}{path.suffix}.bak"
        shutil.copy2(path, target)
        backups = sorted(paths.BACKUP_DIR.glob(f"{path.stem}.*{path.suffix}.bak"))
        for old in backups[:-10]:
            try:
                old.unlink()
            except OSError:
                pass
    except Exception:
        pass


def save_json_atomic(path: Path, data: Any, backup: bool = True) -> None:
    with _io_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        if backup:
            _backup(path)
        fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise


def read_text(path: Path, max_bytes: int = 262144) -> str:
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    if len(raw) > max_bytes:
        raw = raw[:max_bytes]
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def tail_lines(path: Path, count: int = 200) -> list[str]:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        return [ln.rstrip("\n") for ln in lines[-count:]]
    except OSError:
        return []
