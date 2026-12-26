"""Regression tests for selective, verified removal of photo locations."""

import base64
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from geolocate.exif import ExifTool
from geolocate.models import FileVersion, GeoMatch, GeotagError

# A single black pixel, no metadata.
_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC"
)
_MATCH = GeoMatch(
    12,
    -34,
    56,
    datetime(2025, 2, 12, 10, 7, tzinfo=timezone.utc),
    "精确",
    "高",
    0,
    0,
    "",
)


class LocationRemovalTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name).resolve()
        self.photo = self.folder / "sample.png"
        self.photo.write_bytes(_PNG)
        self.backup = self.folder / "sample.png.locate-backup"

    def seed_photo(self, *tags: str) -> ExifTool:
        try:
            tool = ExifTool()
        except GeotagError as exc:
            self.skipTest(str(exc))
        result = tool._run(["-overwrite_original", *tags, str(self.photo)])
        self.assertEqual(result.returncode, 0, result.stderr)
        return tool

    def test_clear_without_backup_preserves_unrelated_metadata(self) -> None:
        tool = self.seed_photo(
            "-XMP:GPSLatitude=12",
            "-XMP:GPSLongitude=-34",
            "-XMP:LocationShownCity=Test",
            "-IPTC:City=Test",
            "-XMP:CreatorCity=Keep",
            "-XMP:Rating=4",
            "-EXIF:DateTimeOriginal=2025:02:12 10:07:00",
        )

        # Read flattened fields independently of the application's structured query.
        def fields() -> dict:
            result = tool._run(
                [
                    "-j",
                    "-n",
                    "-a",
                    "-G1",
                    "-GPS:all",
                    "-XMP:GPS*",
                    "-XMP:Location*",
                    "-IPTC:City",
                    "-XMP:CreatorCity",
                    "-XMP:Rating",
                    "-DateTimeOriginal",
                    "-api",
                    "ImageHashType=SHA256",
                    "-ImageDataHash",
                    str(self.photo),
                ]
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            record = json.loads(result.stdout)[0]
            record.pop("SourceFile")
            return record

        seed = fields()
        if "File:ImageDataHash" not in seed:
            self.skipTest("ExifTool does not support ImageDataHash for PNG")
        self.assertIn("XMP-exif:GPSLatitude", seed)
        self.assertIn("XMP-iptcExt:LocationShownCity", seed)
        self.assertIn("IPTC:City", seed)
        tool.write_gps(self.photo, _MATCH, create_backup=False)
        self.assertIn("GPS:GPSLatitude", fields())
        update = tool.clear_location(self.photo, create_backup=False)
        backup, _ = update
        self.assertEqual(update.version, FileVersion.from_stat(self.photo.stat()))
        self.assertIsNone(backup)
        self.assertEqual(list(self.folder.iterdir()), [self.photo])
        self.assertEqual(
            fields(),
            {
                "File:ImageDataHash": seed["File:ImageDataHash"],
                "ExifIFD:DateTimeOriginal": "2025:02:12 10:07:00",
                "XMP-iptcCore:CreatorCity": "Keep",
                "XMP-xmp:Rating": 4,
            },
        )

    def test_place_only_clear_keeps_first_backup_and_rejects_repeat(self) -> None:
        tool = self.seed_photo("-XMP:LocationCreatedCity=Test")
        original = self.photo.read_bytes()
        self.assertTrue(tool.read_metadata([self.photo])[0].has_location)
        backup, _ = tool.clear_location(self.photo)
        self.assertEqual(backup, self.backup)
        self.assertEqual(self.backup.read_bytes(), original)

        tool.write_gps(self.photo, _MATCH)
        tool.clear_location(self.photo)
        self.assertFalse(tool.read_metadata([self.photo])[0].has_location)
        cleared = self.photo.read_bytes()
        inode = self.photo.stat().st_ino
        with self.assertRaisesRegex(GeotagError, "没有检测到"):
            tool.clear_location(self.photo)
        self.assertEqual(self.photo.read_bytes(), cleared)
        self.assertEqual(self.photo.stat().st_ino, inode)
        self.assertEqual(self.backup.read_bytes(), original)

    def test_missing_or_changed_hash_cannot_replace_original_without_backup(
        self,
    ) -> None:
        tool = ExifTool(["mock-exiftool"])

        def update(args):
            Path(args[-1]).write_bytes(b"unverified")
            return subprocess.CompletedProcess(args, 0, "", "")

        for before, after in [(None, None), ("a" * 64, "b" * 64)]:

            def read(paths, *, verify):
                self.assertTrue(verify)
                return {
                    paths[0]: {
                        "FileType": "PNG",
                        "GPSLatitude": 12,
                        "ImageDataHash": before,
                    },
                    paths[1]: {"FileType": "PNG", "ImageDataHash": after},
                }

            with (
                self.subTest(before=before, after=after),
                patch.object(tool, "_run", side_effect=update),
                patch.object(tool, "_read_batch", side_effect=read),
                self.assertRaisesRegex(GeotagError, "校验"),
            ):
                tool.clear_location(self.photo, create_backup=False)
            self.assertEqual(self.photo.read_bytes(), _PNG)
            self.assertEqual(list(self.folder.iterdir()), [self.photo])

    def test_residual_location_or_sync_failure_does_not_replace_photo(self):
        tool = ExifTool(["mock-exiftool"])
        original = self.photo.stat().st_ino
        for residual in (True, False):

            def verify_records(paths, **_):
                data = {"FileType": "PNG", "ImageDataHash": "1" * 64}
                remaining = {"LocationShown": [{"City": "Test"}]} if residual else {}
                return {
                    paths[0]: {**data, "GPSLongitude": 35},
                    paths[1]: {**data, **remaining},
                }

            with (
                self.subTest(residual=residual),
                patch.object(
                    tool,
                    "_run",
                    return_value=subprocess.CompletedProcess([], 0, "", ""),
                ),
                patch.object(tool, "_read_batch", side_effect=verify_records),
                patch(
                    "geolocate.exif.os.fsync", side_effect=OSError("disk full")
                ) as sync,
                self.assertRaisesRegex(
                    GeotagError, "未能完全清除" if residual else "disk full"
                ),
            ):
                tool.clear_location(self.photo, create_backup=False)
            self.assertEqual(sync.called, not residual)
            self.assertEqual(self.photo.stat().st_ino, original)
            self.assertEqual(self.photo.read_bytes(), _PNG)
            self.assertEqual(list(self.folder.iterdir()), [self.photo])
