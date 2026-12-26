"""Exercise Windows preview routing without requiring a WebView window."""

from __future__ import annotations

import base64
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from geolocate.models import GeotagError
from geolocate.webview_host import _bind, _jpeg_preview, _preview


class _Event:
    def __iadd__(self, handler):
        return handler


class WindowsPreviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.session = Mock()
        self.photo = Path(__file__).resolve().with_name("sample.CR3")
        self.session.preview_path.return_value = self.photo
        self.session.embedded_preview.return_value = b"embedded camera JPEG"
        self.payload = {"generation": 1, "id": 0, "large": False}

    def _window(self):
        window = SimpleNamespace(
            events=SimpleNamespace(before_show=_Event(), closing=_Event()),
            gui=SimpleNamespace(renderer="edgechromium"),
            native=SimpleNamespace(
                webview=SimpleNamespace(
                    NavigationStarting=_Event(),
                    CoreWebView2InitializationCompleted=_Event(),
                )
            ),
            expose=Mock(),
            get_current_url=lambda: self.photo.as_uri(),
            create_file_dialog=Mock(return_value=[str(self.photo)]),
        )
        with patch("geolocate.webview_host.DesktopSession", return_value=self.session):
            _bind(window, SimpleNamespace(OPEN_DIALOG=10), self.photo)
        window.events.before_show()
        return window, window.expose.call_args.args[0]

    def test_picker_language_tracks_only_successful_preference_changes(self) -> None:
        window, request = self._window()
        window.create_file_dialog.return_value = []
        self.session.handle.side_effect = [
            {"language": "en"}, GeotagError("Save failed"), {"language": "zh-CN"}
        ]
        request("preferences", {})
        request("choose", {"kind": "photos"})
        self.assertTrue(window.create_file_dialog.call_args.kwargs["file_types"][0].startswith("Photos "))
        result = request("save_preferences", {"language": "zh-CN"})
        self.assertIn("error", result)
        request("choose", {"kind": "tracks"})
        self.assertTrue(window.create_file_dialog.call_args.kwargs["file_types"][0].startswith("Tracks "))
        request("save_preferences", {"language": "zh-CN"})
        request("choose", {"kind": "photos"})
        self.assertTrue(window.create_file_dialog.call_args.kwargs["file_types"][0].startswith("照片 "))

    def test_raw_uses_embedded_pixels_and_only_exposes_resized_output(self) -> None:
        _, request = self._window()
        for action in ("preview_path", "embedded_preview"):
            self.assertIn("error", request(action, self.payload))
        self.session.handle.assert_not_called()

        request("choose", {"kind": "photos"})
        with patch(
            "geolocate.webview_host._jpeg_preview", return_value="rendered"
        ) as render:
            response = request("preview", self.payload)
            self.assertEqual(response, {"result": {"src": "rendered"}})
            render.assert_called_once_with(b"embedded camera JPEG", 1120)

    def test_unselected_and_stale_requests_never_reach_decoder(self) -> None:
        with patch("geolocate.webview_host._jpeg_preview") as render:
            with self.assertRaises(GeotagError):
                _preview(self.session, self.payload, [])
            self.session.preview_path.side_effect = GeotagError("stale")
            with self.assertRaises(GeotagError):
                _preview(self.session, self.payload, [str(self.photo)])
            render.assert_not_called()
        self.session.embedded_preview.assert_not_called()

    def test_large_preview_falls_back_without_revealing_decoder_errors(self) -> None:
        photo = self.photo.with_suffix(".heic")
        self.session.preview_path.return_value = photo
        with patch(
            "geolocate.webview_host._jpeg_preview", side_effect=ValueError(str(photo))
        ) as render:
            with self.assertRaises(GeotagError) as error:
                _preview(self.session, dict(self.payload, large=True), [str(photo)])
        self.assertNotIn(str(photo), str(error.exception))
        self.assertEqual(render.call_args_list[0].args, (photo, 3000))
        self.assertEqual(render.call_args_list[1].args, (b"embedded camera JPEG", 3000))

    @unittest.skipUnless(sys.platform == "win32", "requires Windows System.Drawing")
    def test_gdi_downsamples_applies_orientation_and_removes_exif(self) -> None:
        import clr

        clr.AddReference("System.Drawing")
        from System.Drawing import Bitmap
        from System.Drawing.Imaging import ImageFormat
        from System.IO import MemoryStream

        bitmap, stream = Bitmap(40, 20), MemoryStream()
        try:
            bitmap.Save(stream, ImageFormat.Jpeg)
            jpeg = bytes(stream.ToArray())
        finally:
            stream.Dispose()
            bitmap.Dispose()

        # Little-endian TIFF with just one Orientation=6 (90° clockwise) tag.
        exif = bytes.fromhex(
            "457869660000 49492a0008000000 0100 120103000100000006000000 00000000"
        )
        oriented = (
            jpeg[:2]
            + b"\xff\xe1"
            + (len(exif) + 2).to_bytes(2, "big")
            + exif
            + jpeg[2:]
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.jpg"
            path.write_bytes(oriented)
            for source in (oriented, path):
                src = _jpeg_preview(source, 10)
                self.assertTrue(src.startswith("data:image/jpeg;base64,"))
                data = base64.b64decode(src.split(",", 1)[1])
                self.assertNotIn(b"Exif\x00\x00", data)
                # Baseline JPEG frame stores height then width in big-endian.
                offset = data.index(b"\xff\xc0") + 5
                self.assertEqual(data[offset : offset + 4], b"\x00\x0a\x00\x05")
