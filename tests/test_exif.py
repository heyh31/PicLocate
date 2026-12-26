from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from geolocate.exif import ExifTool, parse_exif_datetime
from geolocate.models import FileVersion, GeoMatch, GeotagError

# A generated, single black pixel with no metadata.
_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC"
)
_MATCH = GeoMatch(
    latitude=-21.3456,
    longitude=-120.4321,
    altitude=-123.45,
    gps_time=datetime.fromisoformat("2026-10-24T01:34:13.120+02:00"),
    method="插值",
    confidence="高",
    time_distance_seconds=10,
    track_gap_seconds=20,
    detail="",
)


class ExifTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name).resolve()
        self.path = self.folder / "sample.png"
        self.path.write_bytes(_PNG)
        self.tool = ExifTool(["mock-exiftool"])

    def test_embedded_time_takes_priority_over_separate_fields(self) -> None:
        parsed = parse_exif_datetime(
            "2026:10:24 01:34:13.0012345-0430",
            subsecond="5",
            offset="+02:00",
            assumed_timezone=timezone.utc,
        )
        self.assertEqual(parsed.utcoffset(), -timedelta(hours=4, minutes=30))
        self.assertEqual(parsed.microsecond, 1234)
        with self.assertRaises(ValueError):
            parse_exif_datetime(
                "2026:10:24 01:34:13+12:61", assumed_timezone=timezone.utc
            )

    def test_batch_preserves_order_missing_items_and_duplicate_paths(self) -> None:
        other = self.folder / "other.png"
        other.touch()
        missing = self.folder / "missing.png"
        skipped = self.folder / "skipped.png"
        skipped.touch()
        paths = [self.path, missing, other, skipped, self.path]
        payload = [
            {"SourceFile": str(other), "Error": "bad file"},
            {
                "SourceFile": str(self.path),
                "DateTimeOriginal": "bad date",
                "CreateDate": "2026:10:24 01:34:13",
                "SubSecTimeDigitized": "003",
                "OffsetTimeDigitized": "+02:00",
                "GPSLatitude": 12,
                "GPSLatitudeRef": "S",
                "GPSLongitude": -55,
                "GPSLongitudeRef": "W",
                "GPSAltitude": 4,
                "GPSAltitudeRef": 1,
            },
        ]
        completed = subprocess.CompletedProcess(
            [], 1, json.dumps(payload), "partial failure"
        )
        with patch.object(self.tool, "_run", return_value=completed):
            records = self.tool.read_metadata(paths)
        self.assertEqual([record.path for record in records], paths)
        self.assertEqual(records[0], records[-1])
        self.assertTrue(records[1].error)
        self.assertEqual(records[2].error, "bad file")
        self.assertTrue(records[3].error)
        photo = records[0]
        self.assertIsNone(photo.error)
        self.assertEqual(photo.time_tag, "CreateDate")
        self.assertEqual(
            photo.captured_at, datetime.fromisoformat("2026-10-24T01:34:13.003+02:00")
        )
        self.assertTrue(photo.has_explicit_timezone)
        self.assertEqual(photo.gps_latitude, -12)
        self.assertEqual(photo.gps_longitude, -55)
        self.assertEqual(photo.gps_altitude, -4)

    def test_invalid_json_is_a_recoverable_error(self) -> None:
        completed = subprocess.CompletedProcess([], 0, "<invalid>", "")
        with patch.object(self.tool, "_run", return_value=completed):
            with self.assertRaises(GeotagError):
                self.tool.read_metadata([self.path])

    def test_replacement_during_analysis_blocks_stale_write(self) -> None:
        original = self.path.stat()

        def read_while_replaced(
            arguments: list[str],
        ) -> subprocess.CompletedProcess[str]:
            # Same size and mtime, but this path now identifies a different file.
            other = self.folder / "replacement.png"
            other.write_bytes(_PNG)
            os.utime(other, ns=(original.st_atime_ns, original.st_mtime_ns))
            other.replace(self.path)
            output = json.dumps([{"SourceFile": str(self.path)}])
            return subprocess.CompletedProcess(arguments, 0, output, "")

        with patch.object(self.tool, "_run", side_effect=read_while_replaced) as run:
            photo = self.tool.read_metadata([self.path])[0]
            self.assertEqual(photo.version, FileVersion.from_stat(original))
            with self.assertRaisesRegex(GeotagError, "重新分析"):
                self.tool.write_gps(self.path, _MATCH, expected_version=photo.version)
            run.assert_called_once()
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_invalid_or_naive_location_does_not_start_a_write(self) -> None:
        with patch.object(self.tool, "_run") as run:
            for match in (
                replace(_MATCH, latitude=float("nan")),
                replace(_MATCH, longitude=181),
                replace(_MATCH, altitude=float("inf")),
                replace(_MATCH, gps_time=_MATCH.gps_time.replace(tzinfo=None)),
            ):
                with self.assertRaises(GeotagError):
                    self.tool.write_gps(self.path, match)
            run.assert_not_called()
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_failed_verification_keeps_original_and_cleans_up(self) -> None:
        def mock_tool(arguments: list[str]) -> subprocess.CompletedProcess[str]:
            working = Path(arguments[-1])
            if "-j" in arguments:
                intact = {"FileType": "PNG", "ImageDataHash": "a" * 64}
                output = json.dumps(
                    [
                        {**intact, "SourceFile": str(self.path)},
                        {
                            **intact,
                            "SourceFile": str(working),
                            "GPSLatitude": abs(_MATCH.latitude),
                            "GPSLongitude": _MATCH.longitude,
                        },
                    ]
                )
            else:
                working.write_bytes(b"unverified data")
                output = "1 image files updated"
            return subprocess.CompletedProcess([], 0, output, "")

        with patch.object(self.tool, "_run", side_effect=mock_tool):
            with self.assertRaisesRegex(GeotagError, "GPS 校验"):
                self.tool.write_gps(self.path, _MATCH, create_backup=False)
        self.assertEqual(self.path.read_bytes(), _PNG)
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_explicit_invalid_exiftool_path_is_reported(self) -> None:
        with patch.dict(os.environ, {"LOCATE_EXIFTOOL": str(self.folder / "missing")}):
            with self.assertRaisesRegex(GeotagError, "LOCATE_EXIFTOOL"):
                ExifTool()

    def test_invalid_existing_backup_blocks_replacement(self) -> None:
        backup = self.folder / "sample.png.locate-backup"
        backup.touch()
        inode = self.path.stat().st_ino
        with (
            patch.object(self.tool, "_run") as run,
            self.assertRaisesRegex(GeotagError, "备份"),
        ):
            self.tool.write_gps(self.path, _MATCH)
        run.assert_not_called()
        self.assertEqual(backup.read_bytes(), b"")
        self.assertEqual(self.path.stat().st_ino, inode)

    def test_real_exiftool_round_trip_preserves_first_backup_and_mtime(self) -> None:
        try:
            tool = ExifTool()
        except GeotagError as exc:
            self.skipTest(str(exc))
        setup = tool._run(
            [
                "-overwrite_original",
                "-DateTimeOriginal=2026:10:24 01:34:13",
                "-SubSecTimeOriginal=003",
                "-OffsetTimeOriginal=+02:00",
                str(self.path),
            ]
        )
        self.assertEqual(setup.returncode, 0, setup.stderr)
        original = self.path.read_bytes()
        original_mtime = self.path.stat().st_mtime_ns
        update = tool.write_gps(
            self.path, _MATCH, expected_version=FileVersion.from_stat(self.path.stat())
        )
        backup, _ = update
        self.assertEqual(update.version, FileVersion.from_stat(self.path.stat()))
        self.assertEqual(backup, self.folder / "sample.png.locate-backup")
        assert backup is not None
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(self.path.stat().st_mtime_ns, original_mtime)

        photo = tool.read_metadata([self.path])[0]
        self.assertEqual(
            photo.captured_at, datetime.fromisoformat("2026-10-24T01:34:13.003+02:00")
        )
        self.assertTrue(photo.has_explicit_timezone)
        self.assertAlmostEqual(photo.gps_latitude, _MATCH.latitude, places=5)
        self.assertAlmostEqual(photo.gps_longitude, _MATCH.longitude, places=5)
        self.assertAlmostEqual(photo.gps_altitude, _MATCH.altitude, places=3)
        gps = tool._run(["-j", "-n", "-GPSDateStamp", "-GPSTimeStamp", str(self.path)])
        data = json.loads(gps.stdout)[0]
        self.assertEqual(data["GPSDateStamp"], "2026:10:23")
        self.assertEqual(data["GPSTimeStamp"], "23:34:13.12")

        tool.write_gps(
            self.path, replace(_MATCH, latitude=0, longitude=0, altitude=None)
        )
        self.assertEqual(backup.read_bytes(), original)
        changed = tool.read_metadata([self.path])[0]
        self.assertEqual(changed.gps_latitude, 0)
        self.assertIsNone(changed.gps_altitude)

    @unittest.skipUnless(sys.platform == "darwin", "macOS extended attributes")
    def test_real_exiftool_preserves_macos_attributes_on_both_copies(self) -> None:
        try:
            tool = ExifTool()
        except GeotagError as exc:
            self.skipTest(str(exc))
        key = "test.locate"
        subprocess.run(
            ["/usr/bin/xattr", "-w", key, "synthetic", self.path], check=True
        )
        backup, _ = tool.write_gps(self.path, _MATCH)
        assert backup is not None
        for path in (self.path, backup):
            value = subprocess.check_output(["/usr/bin/xattr", "-p", key, path])
            self.assertEqual(value.strip(), b"synthetic")
