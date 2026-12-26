from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from geolocate.gpx import load_gpx_files
from geolocate.matching import TrackIndex
from geolocate.models import GeotagError, MatchSettings, TrackPoint


def instant(seconds: float) -> datetime:
    return datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)


class GpxTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def gpx(self, tracks: str, name: str = "test.gpx") -> Path:
        path = self.directory / name
        path.write_text(
            f'<gpx xmlns="http://www.topografix.com/GPX/1/1">{tracks}</gpx>',
            encoding="utf-8",
        )
        return path

    def test_sorts_times_in_utc_and_ignores_extension_fields(self) -> None:
        path = self.gpx(
            """
            <trk><trkseg>
              <trkpt lat="3" lon="45">
                <time>2025-01-01T00:00:04</time>
                <extensions><time>1999-01-01T00:00:00Z</time></extensions>
              </trkpt>
              <trkpt lat="-1" lon="-1">
                <time>2025-01-01T08:00:00.2+08:00</time><ele>-3</ele>
              </trkpt>
            </trkseg></trk>"""
        )
        points = load_gpx_files([path])
        self.assertEqual([p.time for p in points], [instant(0.2), instant(4)])
        self.assertIs(points[0].time.tzinfo, timezone.utc)
        self.assertEqual(points[0].altitude, -3)
        self.assertIsNone(points[1].altitude)
        self.assertEqual(points[0].track_id, points[1].track_id)

    def test_drops_invalid_samples_but_keeps_positions_with_bad_elevation(self) -> None:
        path = self.gpx(
            """
            <trk><trkseg>
              <trkpt lon="0"><time>2025-01-01T00:00:00Z</time></trkpt>
              <trkpt lat="nan" lon="0"><time>2025-01-01T00:00:00Z</time></trkpt>
              <trkpt lat="0" lon="-181"><time>2025-01-01T00:00:00Z</time></trkpt>
              <trkpt lat="0" lon="inf"><time>2025-01-01T00:00:00Z</time></trkpt>
              <trkpt lat="0" lon="0"><time>2025-01-01</time></trkpt>
              <trkpt lat="0" lon="0"><time>0001-01-01T00:00:00+08:00</time></trkpt>
              <trkpt lat="0" lon="0"><time>bad</time></trkpt>
              <trkpt lat="0" lon="0"><time>2025-01-01T00:00:01Z</time><ele>nan</ele></trkpt>
              <trkpt lat="0" lon="0"><time>2025-01-01T00:00:02Z</time><ele>bad</ele></trkpt>
            </trkseg></trk>"""
        )
        points = load_gpx_files([path])
        self.assertEqual([p.time for p in points], [instant(1), instant(2)])
        self.assertEqual([p.altitude for p in points], [None, None])

    def test_separates_segments_tracks_and_files(self) -> None:
        first = self.gpx(
            """
            <trk>
              <trkseg><trkpt lat="1" lon="0"><time>2025-01-01T00:00:00Z</time></trkpt></trkseg>
              <trkseg><trkpt lat="2" lon="0"><time>2025-01-01T00:00:10Z</time></trkpt></trkseg>
            </trk>
            <trk><trkpt lat="3" lon="0"><time>2025-01-01T00:00:20Z</time></trkpt></trk>
            """
        )
        second = self.gpx(
            """<trk><trkseg>
            <trkpt lat="4" lon="0"><time>2025-01-01T00:00:30Z</time></trkpt>
            </trkseg></trk>""",
            name="another.gpx",
        )
        index = TrackIndex(load_gpx_files([second, first]))
        settings = MatchSettings(max_nearest_delta_seconds=0)
        self.assertEqual(len({p.track_id for p in index.points}), 4)
        for seconds in (5, 15, 25):
            self.assertIsNone(index.match(instant(seconds), settings))

    def test_reports_missing_malformed_and_empty_inputs(self) -> None:
        with self.assertRaisesRegex(GeotagError, "missing.gpx"):
            load_gpx_files([self.directory / "missing.gpx"])
        with self.assertRaisesRegex(GeotagError, "XML"):
            load_gpx_files([self.gpx("<trk>")])
        with self.assertRaisesRegex(GeotagError, "轨迹点"):
            load_gpx_files([self.gpx("<trk><trkseg/></trk>")])


class MatchingTests(unittest.TestCase):
    def test_crosses_antimeridian_at_gap_limit_with_one_elevation(self) -> None:
        index = TrackIndex(
            [
                TrackPoint(instant(60), 0, -179, 0, "a"),
                TrackPoint(instant(0), 0, 179, None, "a"),
            ]
        )
        match = index.match(
            instant(30), MatchSettings(max_interpolation_gap_seconds=60)
        )
        assert match is not None
        self.assertEqual(match.method, "插值")
        self.assertEqual(abs(match.longitude), 180)
        self.assertEqual(match.altitude, 0)

    def test_gap_too_long_uses_inclusive_nearest_limit(self) -> None:
        index = TrackIndex(
            [
                TrackPoint(instant(0), 0, 1, None, "a"),
                TrackPoint(instant(90), 0, 2, None, "a"),
            ]
        )
        settings = MatchSettings(
            max_interpolation_gap_seconds=60, max_nearest_delta_seconds=10
        )
        match = index.match(instant(80), settings)
        assert match is not None
        self.assertEqual(match.method, "最近点")
        self.assertEqual(match.longitude, 2)
        self.assertIsNone(index.match(instant(79.99), settings))

    def test_true_exact_hit_beats_submillisecond_neighbor_and_interpolation(
        self,
    ) -> None:
        index = TrackIndex(
            [
                TrackPoint(instant(0), 1, 0, None, "a"),
                TrackPoint(instant(10), 2, 0, None, "a"),
                TrackPoint(instant(4.9999), 3, 0, None, "b"),
                TrackPoint(instant(5), 4, 0, None, "b"),
            ]
        )
        match = index.match(instant(5), MatchSettings())
        assert match is not None
        self.assertEqual(match.method, "精确")
        self.assertEqual(match.latitude, 4)

    def test_earlier_long_track_is_still_considered_after_nested_tracks(self) -> None:
        index = TrackIndex(
            [
                TrackPoint(instant(0), 1, 0, None, "outer"),
                TrackPoint(instant(90), 1, 0, None, "outer"),
                TrackPoint(instant(10), 2, 0, None, "inner"),
                TrackPoint(instant(20), 2, 0, None, "inner"),
            ]
        )
        match = index.match(instant(21), MatchSettings())
        assert match is not None
        self.assertEqual(match.method, "插值")
        self.assertEqual(match.latitude, 1)

    def test_preview_obeys_limit_and_preserves_endpoints(self) -> None:
        points = [TrackPoint(instant(i), 0, i, None, "a") for i in range(10)]
        index = TrackIndex(points)
        nearby = index.nearby_segments(instant(5), max_points_per_segment=5)
        self.assertEqual(len(nearby[0]), 5)
        self.assertEqual(nearby[0][0], points[0])
        self.assertEqual(nearby[0][-1], points[-1])
        self.assertEqual(
            len(index.nearby_segments(instant(5), max_points_per_segment=1)[0]), 1
        )
        with self.assertRaises(ValueError):
            index.nearby_segments(instant(5), max_points_per_segment=0)
