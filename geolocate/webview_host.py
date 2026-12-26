"""Windows WebView2 shell. Only the bundled page can call the desktop session."""

from __future__ import annotations

import logging
import shutil
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .desktop import DesktopSession
from .models import IMAGE_EXTENSIONS, RAW_EXTENSIONS, TRACK_EXTENSIONS, GeotagError


def _jpeg_preview(source: Path | bytes, limit: int) -> str:
    """Render only pixels from a selected photo or its embedded JPEG."""
    import clr

    clr.AddReference("System.Drawing")
    from System import Array, Byte, Convert
    from System.Drawing import Bitmap, Color, Graphics, Image, RotateFlipType
    from System.Drawing.Drawing2D import InterpolationMode
    from System.Drawing.Imaging import ImageFormat
    from System.IO import File, FileAccess, FileMode, FileShare, MemoryStream

    with ExitStack() as stack:
        # Keep the input stream alive until GDI+ has finished decoding.
        if isinstance(source, Path):
            stream = File.Open(
                str(source),
                FileMode.Open,
                FileAccess.Read,
                FileShare.Read | FileShare.Delete,
            )
        else:
            stream = MemoryStream(Array[Byte](source), False)
        stack.callback(stream.Dispose)
        image = Image.FromStream(stream, True)
        stack.callback(image.Dispose)
        scale = min(1, limit / max(image.Width, image.Height))
        width = max(1, round(image.Width * scale))
        height = max(1, round(image.Height * scale))

        # A fresh bitmap omits EXIF, GPS and any original embedded thumbnails.
        bitmap = Bitmap(width, height)
        stack.callback(bitmap.Dispose)
        graphics = Graphics.FromImage(bitmap)
        try:
            graphics.Clear(Color.White)
            graphics.InterpolationMode = InterpolationMode.HighQualityBicubic
            graphics.DrawImage(image, 0, 0, width, height)
        finally:
            graphics.Dispose()

        if 0x0112 in image.PropertyIdList:
            raw = bytes(image.GetPropertyItem(0x0112).Value)
            orientation = int.from_bytes(raw, "little")
            if orientation > 8:
                orientation = int.from_bytes(raw, "big")
            transform = {
                2: RotateFlipType.RotateNoneFlipX,
                3: RotateFlipType.Rotate180FlipNone,
                4: RotateFlipType.Rotate180FlipX,
                5: RotateFlipType.Rotate90FlipX,
                6: RotateFlipType.Rotate90FlipNone,
                7: RotateFlipType.Rotate270FlipX,
                8: RotateFlipType.Rotate270FlipNone,
            }.get(orientation)
            if transform is not None:
                bitmap.RotateFlip(transform)

        output = MemoryStream()
        stack.callback(output.Dispose)
        bitmap.Save(output, ImageFormat.Jpeg)
        return "data:image/jpeg;base64," + Convert.ToBase64String(output.ToArray())


def _preview(session: DesktopSession, payload: dict, selected: list[str]) -> str:
    path = session.preview_path(payload)
    if str(path) not in selected:
        raise GeotagError("图片选择已改变，请重新分析。")
    large = payload.get("large", False)
    if not isinstance(large, bool):
        raise GeotagError("预览尺寸无效。")
    limit = 3000 if large else 1120
    if path.suffix.lower() not in RAW_EXTENSIONS:
        try:
            return _jpeg_preview(path, limit)
        except Exception:
            # Some camera formats have a JPEG preview but no Windows decoder.
            pass
    try:
        return _jpeg_preview(session.embedded_preview(payload), limit)
    except Exception:
        raise GeotagError("无法为这张照片生成预览。") from None


def _choose(window, webview, kind: str, *, language: str = "zh-CN") -> list[Path]:
    # pywebview 6 moved the file dialog constants into an enum.
    dialogs = getattr(webview, "FileDialog", None)
    if kind == "folder":
        folder = window.create_file_dialog(
            dialogs.FOLDER if dialogs else webview.FOLDER_DIALOG
        )
        if not folder:
            return []
        paths = sorted(
            path
            for path in Path(folder[0]).iterdir()
            if path.suffix.lower() in TRACK_EXTENSIONS and path.is_file()
        )
        if not paths:
            raise GeotagError("所选文件夹中没有 GPX 或 CSV 轨迹文件。")
        return paths
    if kind not in ("photos", "tracks"):
        raise GeotagError("不支持的文件类型。")

    extensions = IMAGE_EXTENSIONS if kind == "photos" else TRACK_EXTENSIONS
    if kind == "photos":
        label = "Photos" if language == "en" else "照片"
    else:
        label = "Tracks" if language == "en" else "轨迹"
    pattern = ";".join(f"*{ext}" for ext in sorted(extensions))
    selected = window.create_file_dialog(
        dialogs.OPEN if dialogs else webview.OPEN_DIALOG,
        allow_multiple=True,
        file_types=(f"{label} ({pattern})",),
    )
    paths = [Path(name) for name in selected or ()]
    if any(path.suffix.lower() not in extensions for path in paths):
        raise GeotagError("请选择支持的文件格式。")
    return paths


def _is_entry(url: str, entry: Path) -> bool:
    try:
        parsed = urlsplit(str(url))
        return (
            parsed.scheme == "file"
            and not parsed.netloc
            and Path(url2pathname(parsed.path)) == entry
        )
    except ValueError:
        return False


def _bind(window, webview, entry: Path) -> None:
    session = DesktopSession()
    selection = {"photos": [], "tracks": []}
    language = "zh-CN"
    busy_lock = Lock()
    preview_lock = Lock()

    def request(action: str, payload: dict) -> dict:
        nonlocal language
        try:
            if not _is_entry(window.get_current_url(), entry):
                return {"error": "仅允许内置页面访问本机文件。"}
            if not isinstance(payload, dict):
                return {"error": "请求格式不正确。"}
            if action in ("preferences", "save_preferences"):
                result = session.handle(action, payload)
                if result.get("language") in ("en", "zh-CN"):
                    language = result["language"]
                return {"result": result}
            payload = {
                key: value
                for key, value in payload.items()
                if key not in ("photos", "tracks", "path")
            }
            if action == "preview":
                # Avoid decoding multiple full-resolution originals concurrently.
                with preview_lock:
                    src = _preview(session, payload, selection["photos"])
                return {"result": {"src": src}}
            if action in ("info", "nearby", "edit"):
                return {"result": session.handle(action, payload)}
            if action not in (
                "choose",
                "inspect",
                "analyze",
                "write",
                "clear_location",
            ):
                raise GeotagError("未知的操作。")
            if not busy_lock.acquire(blocking=False):
                raise GeotagError("正在处理，请稍候。")
            try:
                if action == "choose":
                    kind = payload.get("kind")
                    paths = _choose(window, webview, kind, language=language)
                    if paths:
                        key = "tracks" if kind == "folder" else kind
                        selection[key] = [str(path.resolve()) for path in paths]
                    return {"result": {"names": [path.name for path in paths]}}
                if action == "inspect":
                    payload = {"photos": selection["photos"]}
                elif action == "analyze":
                    payload.update(selection)
                return {"result": session.handle(action, payload)}
            finally:
                busy_lock.release()
        except GeotagError as exc:
            return {"error": str(exc)}
        except Exception:
            logging.exception("Windows desktop request failed")
            return {"error": "操作失败，请检查文件和读写权限。"}

    def on_closing() -> bool:
        # Once closing starts, a queued write must not be allowed to start.
        return busy_lock.acquire(blocking=False)

    def check_navigation(_sender, args) -> None:
        if not _is_entry(args.Uri, entry):
            args.Cancel = True

    def on_ready(sender, args) -> None:
        if args.IsSuccess:
            settings = sender.CoreWebView2.Settings
            settings.UserAgent = f"{settings.UserAgent} PicLocate/0.2"

    def before_show() -> None:
        if window.gui.renderer != "edgechromium":
            # Older pywebview releases fall back to Internet Explorer.
            window.events.shown += unsupported
            return
        view = window.native.webview
        view.NavigationStarting += check_navigation
        view.CoreWebView2InitializationCompleted += on_ready
        window.expose(request)

    def unsupported() -> None:
        window.create_confirmation_dialog(
            "PicLocate", "请先安装 Microsoft Edge WebView2 运行时，再打开 PicLocate。"
        )
        window.destroy()

    window.events.before_show += before_show
    window.events.closing += on_closing


def run() -> None:
    import webview

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    webview.settings["ALLOW_FILE_URLS"] = False
    # pywebview generates its JS API with Function and uses eval for replies.
    # Keep that permission local to this Windows instance, with scripts still
    # restricted to the packaged assets and no HTTP server.
    with TemporaryDirectory(prefix="piclocate-web-") as directory:
        root = Path(directory).resolve()
        shutil.copytree(Path(__file__).with_name("web"), root, dirs_exist_ok=True)
        entry = root / "index.html"
        html = entry.read_text(encoding="utf-8")
        entry.write_text(
            html.replace("script-src 'self';", "script-src 'self' 'unsafe-eval';"),
            encoding="utf-8",
        )
        window = webview.create_window(
            "PicLocate", url=entry.as_uri(), width=1180, height=800, min_size=(900, 660)
        )
        _bind(window, webview, entry)
        webview.start(gui="edgechromium")
