from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from geolocate import (
    ExifTool,
    GeotagError,
    ImageMetadata,
    MatchSettings,
    TrackIndex,
    TrackPoint,
    analyze_files,
    analyze_photos,
    write_photos,
)
from geolocate.models import FileVersion

UTC_TIME = datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)


class WorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.index = TrackIndex([TrackPoint(UTC_TIME, 10, 20, None, "example")])
        self.photo = ImageMetadata(Path("test.jpg"), UTC_TIME, "DateTimeOriginal")
        self.tool = Mock(spec=ExifTool)

    def test_analysis_is_read_only_and_corrects_wall_time_before_matching(self) -> None:
        with TemporaryDirectory() as directory:
            track = Path(directory) / "example.gpx"
            track.write_text(
                "<gpx><trk><trkseg>"
                '<trkpt lat="10" lon="20"><time>2024-01-01T00:00:00Z</time></trkpt>'
                '<trkpt lat="12" lon="22"><time>2024-01-01T00:02:00Z</time></trkpt>'
                "</trkseg></trk></gpx>",
                encoding="utf-8",
            )
            # Both cameras display a time 15 s behind the same instant.
            first = replace(self.photo, captured_at=UTC_TIME.replace(hour=8, second=45))
            second = replace(
                self.photo,
                path=Path("with-zone.jpg"),
                captured_at=datetime.fromisoformat("2023-12-31T19:00:45-05:00"),
                has_explicit_timezone=True,
            )
            self.tool.read_metadata.return_value = [first, second]
            rows, index = analyze_files(
                [first.path, second.path],
                [track],
                MatchSettings(camera_offset_seconds=15),
                self.tool,
            )
        self.assertEqual(len(index.points), 2)
        self.assertEqual(rows[0].corrected_utc, UTC_TIME.replace(minute=1))
        self.assertEqual(rows[0].match, rows[1].match)
        self.assertEqual(rows[0].match.latitude, 11)
        self.assertEqual(rows[0].match.longitude, 21)
        self.tool.write_gps.assert_not_called()

    def test_incomplete_metadata_is_reported_per_photo(self) -> None:
        self.tool.read_metadata.return_value = [
            replace(self.photo, captured_at=None),
            replace(self.photo, error="unreadable"),
            self.photo,
        ]
        rows = analyze_photos(
            [], self.index, MatchSettings(timezone_name="UTC"), self.tool
        )
        self.assertIsNone(rows[0].match)
        self.assertEqual(rows[1].status, "unreadable")
        self.assertEqual(rows[2].match.method, "精确")

    def test_skips_ambiguous_and_nonexistent_wall_times(self) -> None:
        self.tool.read_metadata.return_value = [
            replace(self.photo, captured_at=datetime(2024, 11, 3, 1, 30)),
            replace(self.photo, captured_at=datetime(2024, 3, 10, 2, 30)),
        ]
        settings = MatchSettings(timezone_name="America/New_York")
        for row in analyze_photos([], self.index, settings, self.tool):
            self.assertIsNone(row.corrected_utc)
            self.assertIn("时区切换", row.status)

    def test_invalid_settings_do_not_reach_exiftool(self) -> None:
        for field, value in [
            ("max_nearest_delta_seconds", -1),
            ("max_interpolation_gap_seconds", 0),
            ("camera_offset_seconds", float("nan")),
            ("max_nearest_delta_seconds", float("inf")),
        ]:
            with self.subTest(field=field), self.assertRaises(GeotagError):
                MatchSettings(**{field: value})
        for name in ("No/SuchZone", "../UTC", ""):
            with self.subTest(name=name), self.assertRaises(GeotagError):
                analyze_photos(
                    [], self.index, MatchSettings(timezone_name=name), self.tool
                )
        self.tool.read_metadata.assert_not_called()

    def test_batch_skips_unmatched_and_preserves_manual_position_after_failure(
        self,
    ) -> None:
        version = FileVersion(1, 2, 3, 4)
        other = replace(self.photo, path=Path("other.jpg"), version=version)
        self.tool.read_metadata.return_value = [
            replace(self.photo, captured_at=None),
            self.photo,
            other,
        ]
        missing, first, second = analyze_photos(
            [], self.index, MatchSettings(timezone_name="UTC"), self.tool
        )
        edited = second.with_location(0, -40)
        self.assertEqual(second.match.latitude, 10)
        self.assertEqual(edited.match.longitude, -40)
        with self.assertRaises(ValueError):
            second.with_location(100, 40)
        with self.assertRaises(GeotagError):
            missing.with_location(1, 2)

        self.tool.write_gps.side_effect = [GeotagError("只读"), None]
        report = write_photos([missing, first, edited], self.tool)
        self.assertEqual(report.failed, {first.metadata.path: "只读"})
        self.assertEqual(report.succeeded, [other.path])
        self.assertEqual(self.tool.write_gps.call_count, 2)
        self.tool.write_gps.assert_called_with(
            other.path, edited.match, create_backup=True, expected_version=version
        )
