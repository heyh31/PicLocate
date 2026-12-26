"""Launch PicLocate via python -m geolocate or the piclocate command."""

from __future__ import annotations

import sys
from pathlib import Path

from .exif import ExifTool
from .models import MatchSettings


def _check_installation() -> None:
    """Verify dependencies without accessing user files or contacting a tile server."""
    from zoneinfo import ZoneInfo

    ZoneInfo(MatchSettings().timezone_name)
    if not ExifTool().version():
        raise RuntimeError("无法获取 ExifTool 版本。")
    web = Path(__file__).parent / "web"
    for name in (
        "index.html",
        "style.css",
        "piclocate.svg",
        "welcome.svg",
        "app.js",
        "i18n.js",
        "messages.js",
        "settings.js",
        "preview.js",
        "map.js",
        "map.css",
        "leaflet/leaflet.js",
        "leaflet/leaflet.css",
        "leaflet/LICENSE",
    ):
        if not (web / name).is_file():
            raise RuntimeError(f"缺少界面资源 {name}")
    if sys.platform == "darwin":
        from .macos import run

        run()
    elif sys.platform == "win32":
        import webview

        if not hasattr(webview, "create_window"):
            raise RuntimeError("请检查 pywebview 安装。")
    else:
        from .ui.view import MainWindow

        window = MainWindow()
        window.withdraw()
        window.update_idletasks()
        window.destroy()


def main() -> None:
    if "--check" in sys.argv[1:]:
        _check_installation()
        return
    if sys.platform == "darwin":
        from .macos import run
    elif sys.platform == "win32":
        from .webview_host import run
    else:
        try:
            from .ui import run
        except ImportError as exc:
            if exc.name not in {"tkinter", "_tkinter"}:
                raise
            raise SystemExit("当前 Python 缺少 Tk 支持，请安装 Tkinter。") from exc
    run()


if __name__ == "__main__":
    main()
