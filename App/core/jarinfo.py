from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

_CACHE: dict[str, dict[str, Any]] = {}


def java_for_major(major: int) -> int:
    if major <= 52:
        return 8
    if major <= 55:
        return 11
    if major <= 61:
        return 17
    if major <= 65:
        return 21
    if major <= 69:
        return 25
    return 26


def inspect_jar(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    key = str(p)
    try:
        st = p.stat()
        cache_key = f"{key}:{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        cache_key = key
    if cache_key in _CACHE:
        return _CACHE[cache_key]

    info: dict[str, Any] = {
        "major": 0,
        "java": 8,
        "multi_release": False,
        "main_class": "",
        "class_count": 0,
        "error": "",
    }
    if not p.is_file():
        info["error"] = "not found"
        return info
    try:
        with zipfile.ZipFile(p) as z:
            counts: dict[int, int] = {}
            for name in z.namelist():
                if not name.endswith(".class"):
                    continue
                if name.startswith("META-INF/versions/"):
                    continue
                info["class_count"] += 1
                try:
                    with z.open(name) as f:
                        head = f.read(8)
                except Exception:
                    continue
                if len(head) >= 8 and head[:4] == b"\xca\xfe\xba\xbe":
                    major = int.from_bytes(head[6:8], "big")
                    counts[major] = counts.get(major, 0) + 1
                if info["class_count"] >= 30000:
                    break
            if counts:
                info["major"] = max(counts)
                info["java"] = java_for_major(info["major"])
            try:
                manifest = z.read("META-INF/MANIFEST.MF").decode("utf-8", "replace")
                for line in manifest.splitlines():
                    low = line.lower()
                    if low.startswith("main-class:"):
                        info["main_class"] = line.split(":", 1)[1].strip()
                    elif low.startswith("multi-release:"):
                        info["multi_release"] = line.split(":", 1)[1].strip().lower() == "true"
            except KeyError:
                pass
    except Exception as exc:
        info["error"] = repr(exc)
    _CACHE[cache_key] = info
    return info


def choose_version(required: int, available: list[int]) -> int:
    candidates = sorted(v for v in available if v >= required)
    if candidates:
        return candidates[0]
    return max(available) if available else required
