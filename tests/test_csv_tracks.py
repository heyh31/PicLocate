import unittest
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
    analyze_files,
    load_track_files,
)

START = datetime(2024, 1, 1, tzinfo=timezone.utc)
HEADER = "timestamp,longitude,latitude\n"


class CsvTrackTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def track(self, content: str, name: str = "track.csv") -> Path:
        path = self.folder / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_read_only_preview_handles_seconds_and_milliseconds(self) -> None:
        track = self.track(
            "\ufeff Latitude ,NOTE, TIMESTAMP ,Longitude,Altitude\n"
            '-10,"near, here",1704067200.25,120,-4\n'
            "-6,,1704067220250,128,12\n",
            "export.CSV",
        )
        photo = self.folder / "sample.jpg"
        captured = START.replace(second=5, microsecond=250000)
        tool = Mock(spec=ExifTool)
        tool.read_metadata.return_value = [
            ImageMetadata(
                photo, captured, "DateTimeOriginal", has_explicit_timezone=True
            )
        ]
        rows, index = analyze_files([photo], [track], MatchSettings(), tool)
        self.assertEqual(len(index.points), 2)
        match = rows[0].match
        self.assertIsNotNone(match)
        self.assertEqual(match.method, "插值")
        self.assertEqual(
            (match.latitude, match.longitude, match.altitude), (-9, 122, 0)
        )
        tool.write_gps.assert_not_called()

    def test_skips_bad_rows_but_keeps_points_with_bad_altitude(self) -> None:
        track = self.track(
            "timestamp,longitude,latitude,altitude,deleted\n"
            "bad,12,30,0,0\n"
            "1704067201,181,30,0,0\n"
            "1704067202,12,nan,0,0\n"
            "1704067203,12,30,0,1\n"
            "1704067204,12,30,0,2\n"
            "1704067200,12,30,bad,0\n"
        )
        (point,) = load_track_files([track])
        self.assertEqual(point.time, START)
        self.assertIsNone(point.altitude)

    def test_rejects_empty_files_and_missing_columns(self) -> None:
        for text in ("", HEADER, "time,longitude,latitude\n1704067200,1,2\n"):
            with self.subTest(text=text), self.assertRaises(GeotagError):
                load_track_files([self.track(text)])

    def test_does_not_interpolate_between_files(self) -> None:
        first = self.track(HEADER + "1704067200,10,20\n")
        other = self.track(HEADER + "1704067210,11,21\n", "other.csv")
        gpx = self.track(
            '<gpx><trk><trkseg><trkpt lat="22" lon="12">'
            "<time>2024-01-01T00:00:20Z</time></trkpt></trkseg></trk></gpx>",
            "other.gpx",
        )
        index = TrackIndex(load_track_files([gpx, first, other]))
        self.assertEqual(len({point.track_id for point in index.points}), 3)
        settings = MatchSettings(max_nearest_delta_seconds=0)
        for second in (5, 15):
            self.assertIsNone(index.match(START.replace(second=second), settings))
