from __future__ import annotations

import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from geolocate.core import (
    MatchSettings,
    TrackIndex,
    TrackPoint,
    parse_exif_datetime,
)


def utc(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2026, 7, 17, hour, minute, second, tzinfo=timezone.utc)


class TrackIndexTests(unittest.TestCase):
    def test_interpolates_between_points_in_same_segment(self) -> None:
        index = TrackIndex(
            [
                TrackPoint(utc(10, 0), 30.0, 120.0, 10.0, "track#1"),
                TrackPoint(utc(10, 2), 32.0, 124.0, 30.0, "track#1"),
            ]
        )
        match = index.match(
            utc(10, 1),
            MatchSettings(max_interpolation_gap_seconds=180),
        )
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.method, "插值")
        self.assertAlmostEqual(match.latitude, 31.0)
        self.assertAlmostEqual(match.longitude, 122.0)
        self.assertAlmostEqual(match.altitude or 0.0, 20.0)

    def test_does_not_interpolate_across_track_segments(self) -> None:
        index = TrackIndex(
            [
                TrackPoint(utc(10, 0), 30.0, 120.0, None, "track#1"),
                TrackPoint(utc(10, 2), 32.0, 124.0, None, "track#2"),
            ]
        )
        match = index.match(
            utc(10, 1),
            MatchSettings(
                max_interpolation_gap_seconds=180,
                max_nearest_delta_seconds=30,
            ),
        )
        self.assertIsNone(match)

    def test_uses_nearest_point_inside_tolerance(self) -> None:
        index = TrackIndex([TrackPoint(utc(10, 0), 30.0, 120.0, None, "track#1")])
        match = index.match(
            utc(10, 0, 45),
            MatchSettings(max_nearest_delta_seconds=60),
        )
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.method, "最近点")
        self.assertEqual(match.time_distance_seconds, 45)

    def test_overlapping_tracks_choose_denser_segment(self) -> None:
        index = TrackIndex(
            [
                TrackPoint(utc(10, 0), 10.0, 110.0, None, "sparse"),
                TrackPoint(utc(10, 10), 20.0, 120.0, None, "sparse"),
                TrackPoint(utc(10, 4), 30.0, 130.0, None, "dense"),
                TrackPoint(utc(10, 6), 32.0, 132.0, None, "dense"),
            ]
        )
        match = index.match(
            utc(10, 5),
            MatchSettings(max_interpolation_gap_seconds=900),
        )
        self.assertIsNotNone(match)
        assert match is not None
        self.assertAlmostEqual(match.latitude, 31.0)
        self.assertEqual(match.track_gap_seconds, 120)

    def test_nearby_segments_are_bounded_by_time_window(self) -> None:
        index = TrackIndex(
            [
                TrackPoint(utc(9, 0), 1.0, 1.0, None, "track#1"),
                TrackPoint(utc(10, 0), 2.0, 2.0, None, "track#1"),
                TrackPoint(utc(10, 1), 3.0, 3.0, None, "track#1"),
                TrackPoint(utc(11, 0), 4.0, 4.0, None, "track#1"),
            ]
        )
        segments = index.nearby_segments(
            utc(10, 0),
            window_seconds=90,
        )
        self.assertEqual(len(segments), 1)
        self.assertEqual([point.latitude for point in segments[0]], [2.0, 3.0])


class ExifDateTests(unittest.TestCase):
    def test_uses_assumed_timezone_when_exif_has_no_offset(self) -> None:
        parsed = parse_exif_datetime(
            "2026:07:17 18:43:20",
            subsecond="60",
            assumed_timezone=ZoneInfo("Asia/Shanghai"),
        )
        self.assertEqual(parsed.utcoffset().total_seconds(), 8 * 3600)
        self.assertEqual(parsed.microsecond, 600000)

    def test_explicit_offset_overrides_assumed_timezone(self) -> None:
        parsed = parse_exif_datetime(
            "2026:07:17 18:43:20-04:00",
            assumed_timezone=ZoneInfo("Asia/Shanghai"),
        )
        self.assertEqual(parsed.utcoffset().total_seconds(), -4 * 3600)


if __name__ == "__main__":
    unittest.main()
