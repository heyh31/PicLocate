"""Check RAW preview selection using synthetic JPEG marker streams."""

from __future__ import annotations

import base64
import json
import struct
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from geolocate.exif import ExifTool
from geolocate.models import RAW_EXTENSIONS, GeotagError
from geolocate.preview import embedded_jpeg


def marker(code, payload):
    return b"\xff" + bytes([code]) + struct.pack(">H", len(payload) + 2) + payload


def frame(width, height, exif=b""):
    # Only marker boundaries and dimensions are read by the preview selector.
    header = marker(0xE1, b"Exif\0\0" + exif) if exif else b""
    frame_info = marker(0xC0, struct.pack(">BHHB", 8, height, width, 1))
    return b"\xff\xd8" + header + frame_info + marker(0xDA, b"") + b"\xff\xd9"


def encode(jpeg):
    return "base64:" + base64.b64encode(jpeg).decode("ascii")


class RawPreviewTests(unittest.TestCase):
    def test_extracts_one_photo_and_selects_largest_valid_frame(self):
        full = frame(3000, 2000)
        response = SimpleNamespace(
            stdout=json.dumps(
                [
                    {
                        ":ThumbnailImage": encode(frame(160, 100, b"x" * 9000)),
                        ":JpgFromRaw": encode(b"not a JPEG"),
                        ":PreviewImage": encode(frame(1200, 900)),
                        "Copy1:PreviewImage": encode(full),
                    }
                ]
            )
        )
        path = Path("示例 Photo.CR3").resolve()
        self.assertIn(path.suffix.lower(), RAW_EXTENSIONS)
        tool = ExifTool(["exiftool"])
        with patch.object(tool, "_run", return_value=response) as run:
            self.assertEqual(tool.read_preview(path), full)
        run.assert_called_once()
        args = run.call_args.args[0]
        self.assertEqual(args[-1], str(path))
        self.assertIn("-JpgFromRaw", args)
        self.assertIn("-PreviewImage", args)

    def test_orientation_replaces_conflicting_preview_exif(self):
        for orientation in range(1, 9):
            with self.subTest(orientation=orientation):
                jpeg = embedded_jpeg(
                    {
                        ":Orientation": orientation,
                        "Copy1:Orientation": 1,
                        ":JpgFromRaw": encode(frame(360, 240, b"old tags")),
                    }
                )
                self.assertNotIn(b"old tags", jpeg)
                self.assertEqual(jpeg.count(b"Exif\0\0"), 1)
                tiff = jpeg[jpeg.index(b"Exif\0\0") + 6 :]
                self.assertEqual(tiff[:4], b"II*\0")
                self.assertEqual(
                    struct.unpack_from("<HHHIH", tiff, 8), (1, 274, 3, 1, orientation)
                )
                self.assertTrue(jpeg.endswith(frame(360, 240)[2:]))

    def test_corrupt_or_missing_previews_are_recoverable(self):
        for data in (
            "",
            "base64:%",
            encode(b"\xff\xd8\xff\xe1\x7f\xff"),
            encode(b"\xff\xd8"),
        ):
            with self.subTest(data=data), self.assertRaises(GeotagError):
                embedded_jpeg({":PreviewImage": data})
        for output in ("", "null", "[]", "bad JSON", "[{}]"):
            tool = ExifTool(["exiftool"])
            with patch.object(
                tool, "_run", return_value=SimpleNamespace(stdout=output)
            ):
                with self.assertRaises(GeotagError):
                    tool.read_preview(Path("sample.dng"))


if __name__ == "__main__":
    unittest.main()
