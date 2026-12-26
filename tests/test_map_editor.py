from __future__ import annotations

import json
import time
import unittest
from datetime import datetime, timezone
from http.client import HTTPConnection
from unittest.mock import patch
from urllib.parse import urlsplit

from geolocate.map_editor import EditedLocation, MapEditorSession
from geolocate.models import GeoMatch, GeotagError, TrackPoint


class MapEditorTests(unittest.TestCase):
    def make_session(
        self, photo_name: str = "photo.jpg", lifetime_seconds: float = 1800
    ) -> MapEditorSession:
        captured = datetime(2026, 7, 17, 10, 0, tzinfo=timezone.utc)
        automatic = GeoMatch(
            latitude=34.7,
            longitude=135.5,
            altitude=15.0,
            gps_time=captured,
            method="插值",
            confidence="中",
            time_distance_seconds=20,
            track_gap_seconds=120,
            detail="test",
        )
        try:
            session = MapEditorSession(
                photo_name=photo_name,
                current=automatic,
                automatic=automatic,
                track_segments=[
                    [
                        TrackPoint(captured, 34.69, 135.49, 10, "track#1"),
                        TrackPoint(captured, 34.71, 135.51, 20, "track#1"),
                    ]
                ],
                lifetime_seconds=lifetime_seconds,
            )
        except PermissionError:
            self.skipTest("运行环境禁止绑定本机回环端口")
        self.addCleanup(session.stop)
        return session

    def request(
        self, session: MapEditorSession, path: str, payload: object = None
    ) -> tuple[int, dict[str, str], str]:
        # Connect directly, bypassing any system HTTP proxy.
        url = urlsplit(session.url)
        self.assertEqual(url.hostname, "127.0.0.1")
        connection = HTTPConnection(url.netloc, timeout=5)
        try:
            if payload is None:
                connection.request("GET", path)
            else:
                connection.request(
                    "POST",
                    path,
                    body=json.dumps(payload).encode(),
                    headers={"Content-Type": "application/json"},
                )
            with connection.getresponse() as response:
                return (
                    response.status,
                    dict(response.getheaders()),
                    response.read().decode(),
                )
        finally:
            connection.close()

    def test_serves_escaped_filename_and_limits_external_referrer(self) -> None:
        session = self.make_session('照片</title><script>&"__MAP_DATA__.jpg')
        session.start(open_browser=False)
        status, headers, html = self.request(session, f"/?token={session.token}")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Referrer-Policy"], "strict-origin")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertIn("照片&lt;/title&gt;&lt;script&gt;&amp;&quot;__MAP_DATA__.jpg", html)
        self.assertNotIn("照片</title>", html)
        self.assertIn("OpenStreetMap contributors", html)
        self.assertIn("draggable: true", html)
        self.assertIn("34.69", html)

    def test_accepts_one_edit_even_after_the_ui_consumes_it(self) -> None:
        session = self.make_session()
        session.start(open_browser=False)
        payload = {"token": session.token, "latitude": 34.701, "longitude": 135.502}
        # Hold the delayed shutdown while exercising repeated HTTP requests.
        with patch("geolocate.map_editor.threading.Timer"):
            self.assertEqual(self.request(session, "/apply", payload)[0], 200)
            self.assertEqual(session.poll_result(), EditedLocation(34.701, 135.502))
            self.assertEqual(self.request(session, "/apply", payload)[0], 409)
            self.assertEqual(self.request(session, f"/?token={session.token}")[0], 410)
            self.assertIsNone(session.poll_result())

    def test_invalid_input_does_not_consume_token(self) -> None:
        session = self.make_session()
        session.start(open_browser=False)
        self.assertEqual(self.request(session, "/?token=wrong")[0], 403)
        self.assertEqual(self.request(session, "/apply", {"token": "wrong"})[0], 403)
        for value in ([], "x" * 4097, {"token": session.token}):
            self.assertEqual(self.request(session, "/apply", value)[0], 400)
        for latitude, longitude in (
            (91, 0),
            (0, -181),
            (None, 0),
            (True, 0),
            (0, "12.3"),
            (float("nan"), 0),
            (0, float("inf")),
        ):
            with self.subTest(latitude=latitude, longitude=longitude):
                payload = {
                    "token": session.token,
                    "latitude": latitude,
                    "longitude": longitude,
                }
                self.assertEqual(self.request(session, "/apply", payload)[0], 400)
        self.assertIsNone(session.poll_result())
        valid = {"token": session.token, "latitude": 0, "longitude": -180}
        self.assertEqual(self.request(session, "/apply", valid)[0], 200)
        self.assertEqual(session.poll_result(), EditedLocation(0, -180))

    def test_timeout_is_observable_and_stop_is_idempotent(self) -> None:
        session = self.make_session(lifetime_seconds=0.05)
        self.assertFalse(session.is_stopped)
        session.start(open_browser=False)
        deadline = time.monotonic() + 2
        while not session.is_stopped and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(session.is_stopped)
        self.assertIsNone(session.poll_result())
        session.stop()

    def test_browser_failure_closes_server(self) -> None:
        session = self.make_session()
        with patch("geolocate.map_editor.webbrowser.open", return_value=False):
            with self.assertRaises(GeotagError):
                session.start()
        self.assertTrue(session.is_stopped)


if __name__ == "__main__":
    unittest.main()
