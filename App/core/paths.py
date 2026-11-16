from __future__ import annotations

import os
import re
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
APP_ROOT = APP_DIR.parent
WEB_DIR = APP_DIR / "web"
VENDOR_DIR = APP_DIR / "vendor"
SCRIPTS_DIR = APP_DIR / "scripts"

CONFIG_DIR = APP_ROOT / "config"
BACKUP_DIR = CONFIG_DIR / "backups"
TOOLS_DIR = APP_ROOT / "tools"
DATA_DIR = APP_ROOT / "data"
RUN_DIR = DATA_DIR / "run"
LOG_DIR = APP_ROOT / "logs"
RUNTIME_DIR = APP_ROOT / "runtime"
PYTHON_DIR = RUNTIME_DIR / "python3"
JAVA_DIR = RUNTIME_DIR / "Java_path"

APP_NAME = "智恒工具箱"
APP_NAME_EN = "ZHSS Toolbox"

# 发行版本由文件夹名推导：智恒工具箱 → 完整版；
# 智恒工具箱 - 精简版 → 精简版（窗口标题与关于页会体现该标识）。
# 两个版本因此拥有不同的窗口标题，可同时运行且关闭守卫互不误伤。
APP_EDITION = ""
if APP_ROOT.name.startswith(APP_NAME) and APP_ROOT.name != APP_NAME:
    APP_EDITION = APP_ROOT.name[len(APP_NAME):].strip(" -－·")
if APP_EDITION:
    APP_NAME = f"{APP_NAME} - {APP_EDITION}"
APP_TITLE = f"{APP_NAME} · {APP_NAME_EN}"
COMPANY = "by：沐青序"
try:
    # Single source of truth: the VERSION file at the toolbox root, so the
    # About page / window title can never lag behind a release.
    VERSION = (APP_ROOT / "VERSION").read_text(encoding="utf-8").strip() or "1.0.0"
except OSError:
    VERSION = "1.0.0"


def ensure_dirs() -> None:
    for p in (CONFIG_DIR, BACKUP_DIR, TOOLS_DIR, DATA_DIR, RUN_DIR, LOG_DIR):
        p.mkdir(parents=True, exist_ok=True)


def is_url(value: str) -> bool:
    v = (value or "").strip().lower()
    return v.startswith("http://") or v.startswith("https://")


_ENV_RE = re.compile(r"%[A-Za-z_][A-Za-z0-9_]*%|\$\{[A-Za-z_][A-Za-z0-9_]*\}")


def has_env_vars(value: str | None) -> bool:
    return bool(value and _ENV_RE.search(str(value)))


def expand_vars(value: str | None, extra: dict[str, str] | None = None) -> str:
    """Expand %VAR% and ${VAR} using toolbox vars plus the process environment."""
    if value is None:
        return ""
    s = str(value)
    mapping: dict[str, str] = {
        "TOOLBOX_ROOT": str(APP_ROOT),
        "TOOLBOX_RUNTIME": str(RUNTIME_DIR),
        "PYTHON_HOME": str(PYTHON_DIR),
        "JAVA_HOME": "",
    }
    mapping.update({str(k): str(v) for k, v in os.environ.items()})
    if extra:
        mapping.update({str(k): str(v) for k, v in extra.items()})
    for key, val in mapping.items():
        if not val:
            continue
        s = s.replace("%" + key + "%", val).replace("${" + key + "}", val)
    return s


def resolve_path(value: str | None) -> Path | None:
    """Resolve a stored path (relative to APP_ROOT or with env vars) to a Path."""
    if not value:
        return None
    raw = expand_vars(str(value)).strip().replace("\\", "/")
    if not raw or is_url(raw):
        return None
    if raw.startswith("/") and not raw.startswith("//"):
        raw = raw.lstrip("/")
    p = Path(raw)
    if p.is_absolute():
        return p
    return (APP_ROOT / p).resolve()


def path_for_save(value: str | Path | None) -> str:
    """Store paths inside the toolbox as forward-slash relative paths."""
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw or is_url(raw):
        return raw
    if has_env_vars(raw):
        return raw
    p = Path(raw)
    try:
        p = p.resolve()
    except OSError:
        p = p.absolute()
    try:
        rel = p.relative_to(APP_ROOT)
        return rel.as_posix()
    except ValueError:
        return str(p)


def is_inside_root(value: str | Path | None) -> bool:
    p = resolve_path(str(value)) if value else None
    if p is None:
        return False
    try:
        p.resolve().relative_to(APP_ROOT)
        return True
    except (ValueError, OSError):
        return False


def rel_to_root(value: str | Path | None) -> str:
    p = resolve_path(str(value)) if value else None
    if p is None:
        return ""
    try:
        return p.resolve().relative_to(APP_ROOT).as_posix()
    except (ValueError, OSError):
        return str(p)


def display_path(value: str | Path | None) -> str:
    p = resolve_path(str(value)) if value else None
    if p is None:
        return str(value or "")
    return str(p)


def data_path(name: str) -> Path:
    return DATA_DIR / name
