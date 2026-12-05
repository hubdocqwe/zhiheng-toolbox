"""Native WebView2 shell process for the toolbox.

Spawned by app.py with the portable Python.  It creates a native pywebview
window (no browser chrome, default context menus disabled because debug=False).
If WebView2 cannot initialize, the process exits and app.py falls back to the
existing Edge/Chromium app window.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
VENDOR_DIR = APP_DIR / "vendor"
LOG_FILE = APP_DIR.parent / "logs" / "webview.log"


def _log(message: str) -> None:
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--width", type=int, default=1000)
    parser.add_argument("--height", type=int, default=700)
    parser.add_argument("--x", type=int, default=200)
    parser.add_argument("--y", type=int, default=120)
    parser.add_argument("--background", default="#0F131A")
    parser.add_argument("--storage", default="")
    parser.add_argument("--icon", default="")
    args = parser.parse_args()

    sys.path.insert(0, str(VENDOR_DIR))
    try:
        import pythonnet
        try:
            pythonnet.load("netfx")
        except Exception:
            pass
        import webview
    except Exception as exc:  # pragma: no cover - environment dependent
        _log(f"import failed: {type(exc).__name__}: {exc}")
        print(f"webview import failed: {exc}", file=sys.stderr)
        return 1

    try:
        _log(f"starting url={args.url} storage={args.storage}")
        storage = args.storage or None
        if storage:
            Path(storage).mkdir(parents=True, exist_ok=True)
        webview.create_window(
            args.title,
            args.url,
            width=max(640, args.width),
            height=max(400, args.height),
            x=args.x,
            y=args.y,
            min_size=(640, 400),
            text_select=True,
            background_color=args.background,
        )
        webview.start(
            debug=False,
            private_mode=False,
            storage_path=storage,
            icon=args.icon or None,
        )
        _log(f"webview exited url={args.url}")
        return 0
    except Exception as exc:  # pragma: no cover - environment dependent
        _log(f"start failed: {type(exc).__name__}: {exc}")
        print(f"webview start failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
