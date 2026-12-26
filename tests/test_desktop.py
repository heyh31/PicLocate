from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import ANY, Mock, patch

from geolocate import ExifTool, GeotagError, ImageMetadata
from geolocate.desktop import DesktopSession
from geolocate.exif import LocationUpdate
from geolocate.models import FileVersion


class DesktopSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name).resolve()
        track = self.folder / "track.gpx"
        track.write_text(
            "<gpx><trk><trkseg>"
            '<trkpt lat="10" lon="20"><time>2024-01-01T00:00:00Z</time></trkpt>'
            '<trkpt lat="12" lon="22"><time>2024-01-01T00:02:00Z</time></trkpt>'
            "</trkseg></trk></gpx>",
            encoding="utf-8",
        )
        photos = [self.folder / f"{i}.jpg" for i in range(3)]
        for photo in photos[:2]:
            photo.write_bytes(b"synthetic photo")
        self.payload = {
            "photos": list(map(str, photos)),
            "tracks": [str(track)],
            "timezone": "Asia/Shanghai",
            "offset": 15,
            "gap": 2,
            "nearest": 1,
        }
        self.tool = Mock(spec=ExifTool)
        self.tool.version.return_value = "13.55"
        self.tool.read_metadata.return_value = [
            ImageMetadata(
                photos[0],
                datetime(2024, 1, 1, 8, 0, 45),
                "DateTimeOriginal",
                gps_latitude=0,
                gps_longitude=0,
                version=FileVersion.from_stat(photos[0].stat()),
            ),
            ImageMetadata(
                photos[1],
                datetime(2024, 1, 1, 8, 2, 45),
                "CreateDate",
                version=FileVersion.from_stat(photos[1].stat()),
            ),
            ImageMetadata(photos[2], None, None, error=f"Cannot read {photos[2]}"),
        ]
        self.session = DesktopSession(self.tool)
        self.preview = self.session.handle("analyze", self.payload)
        self.selection = {"generation": self.preview["generation"], "id": 0}

    def test_analysis_and_map_messages_do_not_expose_paths(self) -> None:
        info = self.session.handle("info", {})
        self.assertEqual(info["version"], "13.55")
        self.assertTrue(info["appVersion"])
        self.assertNotIn(self.folder.name, json.dumps(self.preview, allow_nan=False))
        self.assertEqual(self.preview["points"], 2)
        first, second, missing = self.preview["rows"]
        self.assertEqual(first["name"], "0.jpg")
        self.assertEqual(first["capture"], "2024-01-01 08:00:45")
        self.assertEqual(first["utc"], "2024-01-01 00:01:00")
        self.assertEqual(first["tag"], "DateTimeOriginal")
        self.assertEqual(first["original"], [0, 0])
        self.assertEqual(first["position"], [11, 21])
        self.assertEqual(first["method"], "插值")
        self.assertEqual(second["method"], "最近点")
        self.assertIsNone(missing["position"])
        self.assertEqual(missing["capture"], "")
        self.assertEqual(
            self.session.handle("nearby", self.selection),
            {"segments": [[[10, 20], [12, 22]]]},
        )
        self.assertEqual(
            self.session.handle("nearby", dict(self.selection, id=2)), {"segments": []}
        )
        self.tool.write_gps.assert_not_called()

    def test_inspect_without_tracks_clears_only_the_selected_photo(self) -> None:
        # Location tags may be present even without coordinates or capture time.
        records = self.tool.read_metadata.return_value
        target = replace(records[1], captured_at=None, time_tag=None, has_location=True)
        records[1] = target
        preview = self.session.handle("inspect", {"photos": self.payload["photos"]})
        selected = {"generation": preview["generation"], "id": 1}
        self.assertEqual(preview["points"], 0)
        self.assertEqual(preview["rows"][0]["original"], [0, 0])
        self.assertTrue(preview["rows"][1]["hasLocation"])
        self.assertIsNone(preview["rows"][1]["original"])
        self.assertTrue(all(row["position"] is None for row in preview["rows"]))
        self.assertEqual(self.session.handle("nearby", selected), {"segments": []})
        self.assertEqual(self.session.preview_path(selected), target.path)
        self.tool.clear_location.assert_not_called()

        row = self.session.handle("clear_location", selected)["row"]
        self.tool.clear_location.assert_called_once_with(
            target.path, create_backup=True, expected_version=target.version
        )
        self.assertEqual(row["id"], 1)
        self.assertTrue(row["cleared"])
        self.assertFalse(row["hasLocation"])
        with self.assertRaises(GeotagError):
            self.session.handle("clear_location", selected)
        self.tool.clear_location.assert_called_once()
        self.tool.write_gps.assert_not_called()

    def test_clear_rejects_invalid_id_generation_and_missing_version(self) -> None:
        for row_id in (-1, 3, True, "0"):
            with self.subTest(row_id=row_id), self.assertRaises(GeotagError):
                self.session.handle("clear_location", dict(self.selection, id=row_id))
        records = self.tool.read_metadata.return_value
        records[0] = replace(records[0], version=None)
        preview = self.session.handle("inspect", {"photos": self.payload["photos"]})
        with self.assertRaisesRegex(GeotagError, "失效"):
            self.session.handle("clear_location", self.selection)
        with self.assertRaisesRegex(GeotagError, "版本"):
            self.session.handle(
                "clear_location", {"generation": preview["generation"], "id": 0}
            )
        self.tool.clear_location.assert_not_called()

    def test_clearing_a_match_retires_its_automatic_and_manual_positions(self) -> None:
        self.session.handle("edit", dict(self.selection, position=[10, -15]))
        row = self.session.handle("clear_location", dict(self.selection, backup=False))[
            "row"
        ]
        first = self.tool.read_metadata.return_value[0]
        self.tool.clear_location.assert_called_once_with(
            first.path, create_backup=False, expected_version=first.version
        )
        for field in ("original", "position", "automatic"):
            self.assertIsNone(row[field])
        self.assertEqual(
            self.session.handle("nearby", self.selection), {"segments": []}
        )
        with self.assertRaises(GeotagError):
            self.session.handle("edit", dict(self.selection, position=None))
        with self.assertRaises(GeotagError):
            self.session.handle("write", dict(self.selection, ids=[1, 0]))
        self.tool.write_gps.assert_not_called()
        self.session.handle("write", dict(self.selection, ids=[1]))
        second = self.tool.read_metadata.return_value[1]
        self.tool.write_gps.assert_called_once_with(
            second.path, ANY, create_backup=True, expected_version=second.version
        )

    def test_write_without_backup_can_be_cleared_using_updated_version(self) -> None:
        second = self.tool.read_metadata.return_value[1]

        def write(path, *args, **kwargs):
            path.write_bytes(b"changed")
            return LocationUpdate(None, "", FileVersion.from_stat(path.stat()))

        self.tool.write_gps.side_effect = write
        self.session.handle("write", dict(self.selection, ids=[1], backup=False))
        self.tool.write_gps.assert_called_once_with(
            second.path, ANY, create_backup=False, expected_version=second.version
        )
        updated = FileVersion.from_stat(second.path.stat())
        self.assertNotEqual(updated, second.version)
        row = self.session.handle("clear_location", dict(self.selection, id=1))["row"]
        self.tool.clear_location.assert_called_once_with(
            second.path, create_backup=True, expected_version=updated
        )
        self.assertTrue(row["cleared"])
        self.assertFalse(row["written"])
        self.assertFalse(row["hasLocation"])

    def test_batch_does_not_authorize_clearing_a_replaced_photo(self) -> None:
        first, second = [m.path for m in self.tool.read_metadata.return_value[:2]]
        writer = ExifTool(["mock-exiftool"])
        self.tool.write_gps.side_effect = writer.write_gps
        self.tool.clear_location.side_effect = writer.clear_location

        def write(arguments):
            if Path(arguments[-1]).name == second.name:
                # Simulate a sync client replacing the first photo during the
                # second write, retaining even its size and modification time.
                incoming = self.folder / "incoming.jpg"
                shutil.copy2(first, incoming)
                incoming.replace(first)
            return subprocess.CompletedProcess(arguments, 0, "", "")

        with (
            patch.object(writer, "_run", side_effect=write) as run,
            patch.object(writer, "_verify_update"),
        ):
            report = self.session.handle("write", dict(self.selection, ids=[0, 1]))
            self.assertEqual(report["succeeded"], [0, 1])
            self.assertEqual(
                self.session.preview_path(dict(self.selection, id=1)), second
            )
            with self.assertRaisesRegex(GeotagError, "原图已变更"):
                self.session.preview_path(self.selection)
            with self.assertRaisesRegex(GeotagError, "原图已变更"):
                self.session.handle("clear_location", self.selection)
            self.assertEqual(run.call_count, 2)

    def test_backup_option_must_be_boolean_before_modifying_any_photo(self) -> None:
        for invalid in (0, 1, "false", None, []):
            payload = dict(self.selection, ids=[0], backup=invalid)
            for action in ("write", "clear_location"):
                with self.subTest(
                    action=action, invalid=invalid
                ), self.assertRaisesRegex(GeotagError, "备份"):
                    self.session.handle(action, payload)
        self.tool.write_gps.assert_not_called()
        self.tool.clear_location.assert_not_called()

    def test_edit_and_restore_preserve_automatic_position(self) -> None:
        edited = self.session.handle("edit", dict(self.selection, position=[0, -45]))[
            "row"
        ]
        self.assertEqual(edited["method"], "手动")
        self.assertEqual(edited["position"], [0, -45])
        self.assertEqual(edited["automatic"], [11, 21])
        restored = self.session.handle("edit", dict(self.selection, position=None))
        self.assertEqual(restored["row"], self.preview["rows"][0])
        self.tool.write_gps.assert_not_called()

    def test_preview_resolves_only_the_analyzed_photo_even_without_a_match(self):
        photo = self.folder / "2.jpg"
        photo.write_bytes(b"temporary fixture")
        payload = dict(self.selection, id=2, path=str(self.folder / "unselected.dng"))
        self.assertEqual(self.session.preview_path(payload), photo)
        self.tool.read_preview.return_value = b"preview"
        self.assertEqual(self.session.embedded_preview(payload), b"preview")
        self.tool.read_preview.assert_called_once_with(photo)
        self.tool.write_gps.assert_not_called()
        for invalid in [True, -1, 3, "2"]:
            with self.assertRaises(GeotagError):
                self.session.preview_path(dict(payload, id=invalid))
        self.session.handle("analyze", self.payload)
        with self.assertRaises(GeotagError):
            self.session.embedded_preview(payload)
        self.tool.read_preview.assert_called_once()

    def test_private_preview_messages_are_not_desktop_actions(self):
        for action in ("preview_path", "embedded_preview"):
            with self.assertRaises(GeotagError):
                self.session.handle(action, self.selection)

    def test_write_preflight_rejects_invalid_batch_before_any_write(self) -> None:
        for ids in ([], [0, 0], [0, 2], [0, -1], [3], [True], ["1"]):
            with self.subTest(ids=ids), self.assertRaises(GeotagError):
                self.session.handle("write", dict(self.selection, ids=ids))
        for position in ([91, 0], [0, float("nan")], [True, 0], [1], "13"):
            with self.subTest(position=position), self.assertRaises(GeotagError):
                self.session.handle("edit", dict(self.selection, position=position))
        self.tool.write_gps.assert_not_called()

    def test_write_uses_manual_position_and_only_failed_rows_may_retry(self) -> None:
        self.session.handle("edit", dict(self.selection, position=[0, -45]))
        self.tool.write_gps.side_effect = [
            None,
            GeotagError(f"图片不可写：{self.folder / '1.jpg'}"),
            None,
        ]
        result = self.session.handle("write", dict(self.selection, ids=[0, 1]))
        self.assertEqual(result["succeeded"], [0])
        self.assertEqual(result["failed"], [{"id": 1, "error": "图片不可写"}])
        self.assertEqual(self.tool.write_gps.call_args_list[0].args[1].longitude, -45)
        with self.assertRaises(GeotagError):
            self.session.handle("write", dict(self.selection, ids=[0]))
        with self.assertRaises(GeotagError):
            self.session.handle("edit", dict(self.selection, position=None))
        retried = self.session.handle("write", dict(self.selection, ids=[1]))
        self.assertEqual(retried, {"succeeded": [1], "failed": []})
        self.assertEqual(self.tool.write_gps.call_count, 3)

    def test_new_or_failed_analysis_invalidates_previous_selection(self) -> None:
        current = self.session.handle("analyze", self.payload)
        with self.assertRaises(GeotagError):
            self.session.handle("write", dict(self.selection, ids=[0]))
        with self.assertRaises(GeotagError) as error:
            self.session.handle(
                "analyze", dict(self.payload, tracks=[str(self.folder / "missing.gpx")])
            )
        self.assertNotIn(self.folder.name, str(error.exception))
        with self.assertRaises(GeotagError):
            self.session.handle(
                "write", {"generation": current["generation"], "ids": [0]}
            )
        self.tool.write_gps.assert_not_called()
