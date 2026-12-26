"""Exercise the Windows track picker without opening any native dialogs."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from geolocate.models import GeotagError
from geolocate.webview_host import _choose


class TrackPickerTests(unittest.TestCase):
    def test_mixed_file_selection_has_a_combined_filter(self) -> None:
        api = SimpleNamespace(FileDialog=SimpleNamespace(OPEN=10))
        window = Mock()
        window.create_file_dialog.return_value = ("a.GpX", "b.CsV")
        self.assertEqual(_choose(window, api, "tracks"), [Path("a.GpX"), Path("b.CsV")])
        options = window.create_file_dialog.call_args.kwargs
        self.assertTrue(options["allow_multiple"])
        self.assertIn("*.csv", options["file_types"][0])
        self.assertIn("*.gpx", options["file_types"][0])
        window.create_file_dialog.return_value = ("a.GPX", "photo.jpg")
        with self.assertRaises(GeotagError):
            _choose(window, api, "tracks")

    def test_folder_contains_only_top_level_tracks(self) -> None:
        api = SimpleNamespace(FOLDER_DIALOG=20)
        window = Mock()
        with TemporaryDirectory() as folder:
            root = Path(folder)
            paths = [root / "a.CSV", root / "b.gPx"]
            for path in paths + [root / "notes.txt"]:
                path.touch()
            nested = root / "nested.csv"
            nested.mkdir()
            (nested / "c.csv").touch()
            window.create_file_dialog.return_value = (folder,)
            self.assertEqual(_choose(window, api, "folder"), paths)
        window.create_file_dialog.return_value = None
        self.assertEqual(_choose(window, api, "folder"), [])
