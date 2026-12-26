"""Exercise desktop settings in temporary macOS and Windows profile directories."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from geolocate.desktop import DesktopSession
from geolocate.models import GeotagError

_DEFAULTS = {"backup": True, "online": False, "coordinateFormat": "decimal", "language": "zh-CN"}
_CUSTOM = {"backup": False, "online": True, "coordinateFormat": "dms", "language": "en"}


class PreferencesTests(unittest.TestCase):
    def setUp(self) -> None:
        profile = TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        root = Path(profile.name).resolve()
        self.local = root / "LocalAppData"
        self.mac = root / "Library" / "Application Support"
        for mock in (
            patch.object(Path, "home", return_value=root),
            patch.dict(os.environ, LOCALAPPDATA=str(self.local)),
            patch("geolocate.preferences.sys", platform="darwin"),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        self.session = DesktopSession()
        self.path = self.mac / "PicLocate" / "preferences.json"

    def test_round_trip_in_new_sessions_on_both_platforms(self) -> None:
        for system, directory in [("darwin", self.mac), ("win32", self.local)]:
            with (
                self.subTest(system=system),
                patch("geolocate.preferences.sys", platform=system),
            ):
                path = directory / "PicLocate" / "preferences.json"
                self.assertEqual(self.session.handle("preferences", {}), _DEFAULTS)
                self.assertFalse(path.parent.exists())
                self.assertEqual(self.session.handle("save_preferences", _CUSTOM), _CUSTOM)
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), _CUSTOM)
                self.assertEqual(DesktopSession().handle("preferences", {}), _CUSTOM)
                self.session.handle("save_preferences", _DEFAULTS)
                self.assertEqual(DesktopSession().handle("preferences", {}), _DEFAULTS)

    def test_legacy_file_keeps_existing_settings_and_defaults_to_chinese(self) -> None:
        legacy = {"backup": False, "online": True, "coordinateFormat": "dms"}
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps(legacy), encoding="utf-8")
        self.assertEqual(
            self.session.handle("preferences", {}), dict(legacy, language="zh-CN")
        )
        with self.assertRaises(GeotagError):
            self.session.handle("save_preferences", legacy)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), legacy)
        self.session.handle("save_preferences", _CUSTOM)
        self.assertEqual(DesktopSession().handle("preferences", {}), _CUSTOM)

    def test_invalid_requests_do_not_change_saved_settings(self) -> None:
        self.session.handle("save_preferences", _CUSTOM)
        for payload in (
            {},
            {"backup": False, "online": True},
            dict(_CUSTOM, backup=0),
            dict(_CUSTOM, online=1),
            dict(_CUSTOM, online="false"),
            dict(_CUSTOM, coordinateFormat="degrees"),
            dict(_CUSTOM, coordinateFormat=None),
            dict(_CUSTOM, language="en-US"),
            dict(_CUSTOM, language="zh"),
            dict(_CUSTOM, language=True),
            dict(_CUSTOM, language=None),
            dict(_CUSTOM, path="photo.jpg"),
        ):
            with self.subTest(payload=payload), self.assertRaises(GeotagError):
                self.session.handle("save_preferences", payload)
        with self.assertRaises(GeotagError):
            self.session.handle("preferences", {"path": "photo.jpg"})
        self.assertEqual(self.session.handle("preferences", {}), _CUSTOM)

    def test_corrupt_file_restores_safe_defaults_without_rewriting_it(self) -> None:
        self.path.parent.mkdir(parents=True)
        for contents in (
            b"\xff",
            b"{",
            b"[]",
            b'{"backup": false, "online": true}',
            b'{"backup": false, "online": true, "coordinateFormat": "invalid"}',
            json.dumps(dict(_CUSTOM, backup=0)).encode(),
            json.dumps(dict(_CUSTOM, language="invalid")).encode(),
            json.dumps(dict(_CUSTOM, extra=True)).encode(),
        ):
            with self.subTest(contents=contents):
                self.path.write_bytes(contents)
                result = self.session.handle("preferences", {})
                self.assertEqual(result, _DEFAULTS)
                self.assertEqual(self.path.read_bytes(), contents)
                result["backup"] = False  # A caller cannot mutate the defaults.
        self.session.handle("save_preferences", _CUSTOM)
        self.assertEqual(self.session.handle("preferences", {}), _CUSTOM)

    def test_failed_replacement_preserves_settings_and_cleans_up(self) -> None:
        self.session.handle("save_preferences", _CUSTOM)
        previous = self.path.read_bytes()
        with patch.object(Path, "replace", side_effect=PermissionError):
            with self.assertRaisesRegex(GeotagError, "保存设置"):
                self.session.handle("save_preferences", _DEFAULTS)
        self.assertEqual(self.path.read_bytes(), previous)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_missing_windows_profile_never_falls_back_to_working_directory(self) -> None:
        with patch("geolocate.preferences.sys", platform="win32"):
            del os.environ["LOCALAPPDATA"]
            self.assertEqual(self.session.handle("preferences", {}), _DEFAULTS)
            with self.assertRaises(GeotagError):
                self.session.handle("save_preferences", _CUSTOM)
