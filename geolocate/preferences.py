"""Persist only desktop preferences, never photo or track paths."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from .models import GeotagError

_DEFAULTS = {
    "backup": True,
    "online": False,
    "coordinateFormat": "decimal",
    "language": "zh-CN",
}


def _preferences_path() -> Path | None:
    if sys.platform == "darwin":
        try:
            folder = Path.home() / "Library" / "Application Support"
        except RuntimeError:
            return None
    elif sys.platform == "win32":
        folder = Path(os.environ.get("LOCALAPPDATA", ""))
    else:
        return None
    if not folder.is_absolute():
        return None
    return folder / "PicLocate" / "preferences.json"


def _validated(values: object) -> dict:
    if (
        not isinstance(values, dict)
        or values.keys() != _DEFAULTS.keys()
        or type(values["backup"]) is not bool
        or type(values["online"]) is not bool
        or not isinstance(values["coordinateFormat"], str)
        or values["coordinateFormat"] not in ("decimal", "dms")
        or not isinstance(values["language"], str)
        or values["language"] not in ("zh-CN", "en")
    ):
        raise GeotagError("设置内容无效。")
    return values.copy()


def load_preferences() -> dict:
    path = _preferences_path()
    if path is not None:
        try:
            values = json.loads(path.read_text(encoding="utf-8"))
            # Older preference files predate the language selector. Upgrade
            # only when reading, keeping the full schema mandatory on save.
            if isinstance(values, dict):
                values.setdefault("language", _DEFAULTS["language"])
            return _validated(values)
        except (OSError, ValueError, RecursionError, GeotagError):
            # Never apply a partial configuration that could turn off backups
            # or enable network access after a damaged settings file.
            pass
    return _DEFAULTS.copy()


def save_preferences(payload: dict) -> dict:
    values = _validated(payload)
    path = _preferences_path()
    if path is None:
        raise GeotagError("找不到本机设置目录。")
    staged = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Close before replacing so this also works on Windows.
        with NamedTemporaryFile(
            "w", dir=path.parent, prefix=".preferences-", encoding="utf-8", delete=False
        ) as stream:
            staged = Path(stream.name)
            json.dump(values, stream)
            stream.flush()
            os.fsync(stream.fileno())
        staged.replace(path)
        staged = None
    except OSError as exc:
        raise GeotagError("无法保存设置，请检查目录权限和可用空间。") from exc
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
    return values
