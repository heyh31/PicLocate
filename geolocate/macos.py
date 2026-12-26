"""Small C ABI between the local desktop session and Apple's WebKit runtime."""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import logging
import os
import platform
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .desktop import DesktopSession
from .models import RAW_EXTENSIONS, GeotagError

_ROOT = Path(__file__).resolve().parent
_CALLBACK = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p)


def _compile_host() -> Path:
    """Cache a local developer build. The distributed app ships a signed library."""
    source = _ROOT / "native" / "Locate.swift"
    cache = Path.home() / "Library" / "Caches" / "org.piclocate.desktop"
    cache.mkdir(parents=True, exist_ok=True)
    revision = hashlib.sha256(source.read_bytes()).hexdigest()[:16]
    target = cache / f"Locate-{platform.machine()}-{revision}.dylib"
    if not target.is_file():
        with TemporaryDirectory(dir=cache) as tmp:
            library = Path(tmp) / "Locate.dylib"
            subprocess.run(
                [
                    "xcrun",
                    "swiftc",
                    "-emit-library",
                    "-framework",
                    "Cocoa",
                    "-framework",
                    "WebKit",
                    str(source),
                    "-o",
                    str(library),
                ],
                check=True,
            )
            library.replace(target)
    return target


def load_host():
    path = _ROOT / "native" / "Locate.dylib"
    if not getattr(sys, "frozen", False):
        path = _compile_host()
    host = ctypes.CDLL(os.fspath(path))
    host.locate_run.argtypes = (ctypes.c_char_p, _CALLBACK)
    host.locate_run.restype = ctypes.c_int32
    return host


def _native_request(session: DesktopSession, action: str, payload: dict) -> dict:
    # These two messages are private to the ImageIO decoder in Locate.swift.
    if action == "preview_path":
        path = session.preview_path(payload)
        return {"path": str(path), "raw": path.suffix.lower() in RAW_EXTENSIONS}
    if action == "embedded_preview":
        return {
            "jpeg": base64.b64encode(session.embedded_preview(payload)).decode("ascii")
        }
    return session.handle(action, payload)


def run() -> None:
    session = DesktopSession()
    response = None

    @_CALLBACK
    def dispatch(data: bytes) -> int:
        # Swift copies each reply before starting the next serial callback.
        nonlocal response
        try:
            message = json.loads(data)
            result = _native_request(session, message["action"], message["payload"])
            encoded = json.dumps(
                {"result": result}, ensure_ascii=False, allow_nan=False
            )
        except GeotagError as exc:
            encoded = json.dumps({"error": str(exc)})
        except Exception:
            logging.exception("Desktop request failed")
            encoded = json.dumps({"error": "无法完成操作，请检查文件和设置。"})
        response = ctypes.create_string_buffer(encoded.encode())
        return ctypes.addressof(response)

    host = load_host()
    result = host.locate_run(os.fsencode(_ROOT / "web" / "index.html"), dispatch)
    if result:
        raise SystemExit(f"无法启动 PicLocate 窗口（{result}）。")
