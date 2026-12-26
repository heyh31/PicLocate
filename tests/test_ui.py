"""Exercise the real Tk event loop with in-memory metadata and mocked dialogs."""

from __future__ import annotations

import os
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from geolocate import ExifTool, GeotagError, ImageMetadata, TrackIndex, TrackPoint
from geolocate.map_editor import EditedLocation

try:
    from geolocate.ui import GeotagApp
except ImportError as exc:
    if exc.name not in {"tkinter", "_tkinter"}:
        raise
    raise unittest.SkipTest("当前 Python 缺少 Tk 支持") from exc


@unittest.skipUnless(os.getenv("LOCATE_RUN_GUI_TESTS") == "1", "需要启用 GUI 测试")
class DesktopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tool = Mock(spec=ExifTool)
        with patch("geolocate.ui.app._check_backend", return_value=(self.tool, "test")):
            self.app = GeotagApp()
            self.addCleanup(self.app.destroy)
            self.app.withdraw()
            self.wait_until_idle()
        instant = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.index = TrackIndex([TrackPoint(instant, 1, 2, None, "demo")])
        self.photo = ImageMetadata(Path("demo.jpg"), instant, "DateTimeOriginal", True)
        self.tool.read_metadata.return_value = [self.photo]

    def wait_until_idle(self) -> None:
        deadline = time.monotonic() + 5
        while self.app._working and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.01)
        self.assertFalse(self.app._working)

    def analyze(self) -> None:
        with patch(
            "geolocate.ui.app.filedialog.askopenfilenames", return_value=["demo.jpg"]
        ):
            self.app.photos_button.invoke()
        self.app._set_tracks((Path("demo.gpx"),))
        with patch(
            "geolocate.workflow.load_track_files", return_value=self.index.points
        ):
            self.app.analyze_button.invoke()
            self.assertTrue(self.app.photos_button.instate(["disabled"]))
            self.wait_until_idle()
        self.assertTrue(self.app.write_selected_button.instate(["!disabled"]))
        self.tool.write_gps.assert_not_called()

    def test_no_autoload_and_stale_results_are_discarded(self) -> None:
        self.assertFalse(self.app.photo_paths or self.app.gpx_paths)
        self.analyze()
        self.app.offset_var.set("-1")
        self.assertFalse(self.app.table.get_children())
        self.assertTrue(self.app.write_all_button.instate(["disabled"]))
        self.analyze()
        self.app._set_tracks((Path("other.gpx"),))
        self.assertFalse(self.app.results)
        self.assertFalse(self.app.track_index)

    def test_worker_error_restores_controls(self) -> None:
        with patch("geolocate.ui.app.messagebox.showerror") as error:
            self.app.analyze_button.invoke()
            self.wait_until_idle()
        self.assertIn("选择", error.call_args.args[1])
        self.assertTrue(self.app.analyze_button.instate(["!disabled"]))

    def test_map_edit_cancel_and_retry_only_unwritten_files(self) -> None:
        self.analyze()
        key = self.app.table.selection()[0]
        with patch("geolocate.ui.app.MapEditorSession") as session:
            self.app.map_button.invoke()
            self.assertTrue(self.app.write_all_button.instate(["disabled"]))
            session.return_value.poll_result.return_value = EditedLocation(-5, 35)
            self.app._poll_map_editor(session.return_value, key)
        self.assertEqual(self.app.results[key].match.latitude, -5)
        self.app.reset_map_button.invoke()
        self.assertEqual(self.app.results[key].match.latitude, 1)

        with patch("geolocate.ui.app.messagebox") as dialog:
            dialog.askyesno.return_value = False
            self.app.write_all_button.invoke()
            self.tool.write_gps.assert_not_called()
            dialog.askyesno.return_value = True
            self.tool.write_gps.side_effect = [GeotagError("read only"), None]
            self.app.write_selected_button.invoke()
            self.wait_until_idle()
            dialog.showwarning.assert_called_once()
            self.app.write_all_button.invoke()
            self.wait_until_idle()
            self.assertEqual(self.tool.write_gps.call_count, 2)
            self.assertTrue(self.app.write_all_button.instate(["disabled"]))
            self.assertEqual(self.app.table.set(key, "status"), "已写入")
