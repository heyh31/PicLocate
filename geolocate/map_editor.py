"""Short-lived loopback service for manually correcting a photo's position."""

from __future__ import annotations

import html
import json
import secrets
import threading
import webbrowser
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from socketserver import TCPServer
from typing import Sequence
from urllib.parse import parse_qs

from .models import GeoMatch, GeotagError, TrackPoint, validate_coordinates


@dataclass(frozen=True, slots=True)
class EditedLocation:
    latitude: float
    longitude: float


def _html_document(
    *,
    photo_name: str,
    current: GeoMatch,
    automatic: GeoMatch,
    track_segments: Sequence[Sequence[TrackPoint]],
    token: str,
    nonce: str,
) -> str:
    data = {
        "current": [current.latitude, current.longitude],
        "automatic": [automatic.latitude, automatic.longitude],
        "tracks": [
            [[point.latitude, point.longitude] for point in segment]
            for segment in track_segments
            if segment
        ],
        "token": token,
    }
    # Only coordinates and the generated token enter JavaScript. Insert the
    # filename last so even names containing template markers stay literal.
    template = files(__package__).joinpath("map.html").read_text(encoding="utf-8")
    return (
        template.replace("__NONCE__", nonce)
        .replace("__MAP_DATA__", json.dumps(data, allow_nan=False))
        .replace("__PHOTO_TITLE__", html.escape(photo_name))
    )


def _parse_location(payload: dict) -> EditedLocation:
    latitude, longitude = payload["latitude"], payload["longitude"]
    # JSON booleans are Python integers but do not represent coordinates.
    if any(type(value) not in (int, float) for value in (latitude, longitude)):
        raise ValueError("坐标必须是数字。")
    validate_coordinates(latitude, longitude)
    return EditedLocation(float(latitude), float(longitude))


class MapEditorSession:
    """Serve one short-lived map page on loopback and receive one edit."""

    def __init__(
        self,
        *,
        photo_name: str,
        current: GeoMatch,
        automatic: GeoMatch,
        track_segments: Sequence[Sequence[TrackPoint]],
        lifetime_seconds: float = 1800,
    ) -> None:
        self.token = secrets.token_urlsafe(24)
        self._nonce = secrets.token_urlsafe(18)
        self._lock = threading.Lock()
        self._stopped = False
        self._accepted = False
        self._result: EditedLocation | None = None
        self._html = _html_document(
            photo_name=photo_name,
            current=current,
            automatic=automatic,
            track_segments=track_segments,
            token=self.token,
            nonce=self._nonce,
        ).encode("utf-8")
        self._server = _MapServer(self)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.05},
            name="piclocate-map-editor",
            daemon=True,
        )
        self._timer = threading.Timer(lifetime_seconds, self.stop)
        self._timer.daemon = True
        host, port = self._server.server_address
        self.url = f"http://{host}:{port}/?token={self.token}"

    @property
    def is_stopped(self) -> bool:
        with self._lock:
            return self._stopped

    def start(self, *, open_browser: bool = True) -> str:
        with self._lock:
            if self._stopped or self._thread.is_alive():
                raise GeotagError("地图校准会话无法重复启动。")
            self._thread.start()
            self._timer.start()
        try:
            if open_browser and not webbrowser.open(self.url, new=1, autoraise=True):
                raise GeotagError("无法打开默认浏览器。请检查系统浏览器设置。")
        except Exception:
            self.stop()
            raise
        return self.url

    def _accept(self, location: EditedLocation) -> bool:
        # Consuming the result in Tk must never make the token usable again.
        with self._lock:
            if self._stopped or self._accepted:
                return False
            self._accepted = True
            self._result = location
            return True

    def _page(self) -> bytes | None:
        with self._lock:
            return None if self._stopped or self._accepted else self._html

    def poll_result(self) -> EditedLocation | None:
        with self._lock:
            result, self._result = self._result, None
            return result

    def stop(self) -> None:
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            self._timer.cancel()
        if self._thread.is_alive():
            self._server.shutdown()
        self._server.server_close()


class _MapServer(ThreadingHTTPServer):
    def __init__(self, session: MapEditorSession) -> None:
        self.session = session
        super().__init__(("127.0.0.1", 0), _MapHandler)

    def server_bind(self) -> None:
        # HTTPServer otherwise blocks the UI on a reverse DNS lookup, even
        # though this service only needs its numeric loopback address.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class _MapHandler(BaseHTTPRequestHandler):
    server: _MapServer
    server_version = "PicLocateMap/1.0"
    timeout = 5

    def do_GET(self) -> None:
        session = self.server.session
        path, _, query = self.path.partition("?")
        if path != "/":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if parse_qs(query).get("token") != [session.token]:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        page = session._page()
        if page is None:
            self.send_error(HTTPStatus.GONE)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        # Tile requests can identify the origin, but never the URL token.
        self.send_header("Referrer-Policy", "strict-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
            f"script-src 'nonce-{session._nonce}' https://unpkg.com; "
            "style-src 'unsafe-inline' https://unpkg.com; "
            "img-src data: https://tile.openstreetmap.org https://unpkg.com; "
            "connect-src 'self'",
        )
        self.end_headers()
        self.wfile.write(page)

    def do_POST(self) -> None:
        session = self.server.session
        if self.path != "/apply":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if self.headers.get_content_type() != "application/json":
            self.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError("invalid body length")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("invalid payload")
            if payload.get("token") != session.token:
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            location = _parse_location(payload)
        except (KeyError, ValueError, RecursionError):
            self.send_error(HTTPStatus.BAD_REQUEST)
            return

        if not session._accept(location):
            self.send_error(HTTPStatus.CONFLICT)
            return
        # Leave time for the browser to receive its response.
        threading.Timer(0.5, session.stop).start()
        body = b'{"ok": true}'
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format: str, *args: object) -> None:
        # Do not log request URLs containing tokens.
        return
