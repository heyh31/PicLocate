"""State and JSON messages for one desktop window, independent of the UI toolkit."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from threading import Lock

from . import __version__
from .exif import ExifTool, LocationUpdate
from .matching import TrackIndex
from .models import FileVersion, GeoMatch, GeotagError, MatchSettings, PhotoResult
from .preferences import load_preferences, save_preferences
from .workflow import analyze_files, write_photos


def _paths(values: list[str]) -> list[Path]:
    if not isinstance(values, list) or not all(
        isinstance(value, str) and Path(value).is_absolute() for value in values
    ):
        raise GeotagError("请通过文件选择器选择文件。")
    return list(dict.fromkeys(Path(value).resolve() for value in values))


def _diagnostic(message: str) -> str:
    # Shell diagnostics may contain absolute paths to originals or working copies.
    if re.search(r"(?<!\w)/\S|\\", message):
        title = message.partition("：")[0]
        if title != message and "/" not in title and "\\" not in title:
            return title
        return "文件操作失败，请检查所选文件和读写权限。"
    return message


def _position(match: GeoMatch | None) -> list[float] | None:
    return [match.latitude, match.longitude] if match else None


def _time(value: datetime | None) -> str:
    return value.isoformat(" ", timespec="seconds")[:19] if value else ""


def _backup_option(payload: dict) -> bool:
    value = payload.get("backup", True)
    if type(value) is not bool:
        raise GeotagError("备份选项无效。")
    return value


class DesktopSession:
    """Keep paths and analysis objects in Python. The view receives row IDs."""

    def __init__(self, exiftool: ExifTool | None = None) -> None:
        self._tool = exiftool
        self._lock = Lock()
        self._generation = 0
        self._index: TrackIndex | None = None
        self._automatic: list[PhotoResult] = []
        self._results: list[PhotoResult] = []
        self._written: set[int] = set()
        self._cleared: set[int] = set()

    @property
    def exiftool(self) -> ExifTool:
        if self._tool is None:
            self._tool = ExifTool()
        return self._tool

    def _check_generation(self, payload: dict) -> None:
        generation = payload.get("generation")
        if (
            not self._results
            or type(generation) is not int
            or generation != self._generation
        ):
            raise GeotagError("分析结果已失效，请重新分析。")

    def preview_path(self, payload: dict) -> Path:
        """Resolve a row for a trusted native decoder. Never accept a page-supplied path."""
        with self._lock:
            self._check_generation(payload)
            row_id = self._check_id(payload.get("id"))
            meta = self._results[row_id].metadata
            path = meta.path
            try:
                if not path.is_file() or path.resolve() != path:
                    raise GeotagError("无法访问原图，请重新选择。")
                if meta.version is not None:
                    if FileVersion.from_stat(path.stat()) != meta.version:
                        raise GeotagError("原图已变更，请重新分析。")
            except OSError:
                raise GeotagError("无法读取原图。") from None
            return path

    def embedded_preview(self, payload: dict) -> bytes:
        path = self.preview_path(payload)
        return self.exiftool.read_preview(path)

    def handle(self, action: str, payload: dict) -> dict:
        """Serialize concurrent WebView calls, including write eligibility checks."""
        if not isinstance(payload, dict):
            raise GeotagError("请求格式不正确。")
        with self._lock:
            try:
                if action == "info":
                    return {"version": self.exiftool.version(), "appVersion": __version__}
                if action == "preferences":
                    if payload:
                        raise GeotagError("读取设置不需要参数。")
                    return load_preferences()
                if action == "save_preferences":
                    return save_preferences(payload)
                if action in ("analyze", "inspect"):
                    return self._analyze(payload, inspect=action == "inspect")
                if action not in ("nearby", "edit", "write", "clear_location"):
                    raise GeotagError("未知的操作。")
                self._check_generation(payload)
                if action == "write":
                    return self._write(payload["ids"], _backup_option(payload))
                if action == "clear_location":
                    return self._clear_location(payload["id"], _backup_option(payload))
                if action == "edit":
                    return self._edit(payload["id"], payload["position"])
                row_id = self._check_id(payload["id"])
                center = self._results[row_id].corrected_utc
                segments = (
                    self._index.nearby_segments(center)
                    if self._index and center
                    else []
                )
                return {
                    "segments": [
                        [[point.latitude, point.longitude] for point in segment]
                        for segment in segments
                    ]
                }
            except (GeotagError, OSError) as exc:
                raise GeotagError(_diagnostic(str(exc))) from exc
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise GeotagError("请求参数无效，请检查时间和坐标。") from exc

    def _analyze(self, payload: dict, *, inspect: bool = False) -> dict:
        # Invalidate the old preview even when loading the new selection fails.
        self._generation += 1
        self._index = None
        self._written.clear()
        self._cleared.clear()
        self._results = []
        self._automatic = []

        photos = _paths(payload["photos"])
        if inspect:
            if not photos:
                raise GeotagError("请先选择照片。")
            self._results = [
                PhotoResult(meta, None, None, meta.error or "查看照片定位")
                for meta in self.exiftool.read_metadata(photos)
            ]
            return self._summary()

        zone = payload["timezone"]
        if not isinstance(zone, str) or not zone.strip():
            raise GeotagError("请填写相机时区。")
        settings = MatchSettings(
            timezone_name=zone.strip(),
            camera_offset_seconds=float(payload["offset"]),
            max_interpolation_gap_seconds=60 * float(payload["gap"]),
            max_nearest_delta_seconds=60 * float(payload["nearest"]),
        )
        tracks = _paths(payload["tracks"])
        self._results, self._index = analyze_files(
            photos, tracks, settings, self.exiftool
        )
        return self._summary()

    def _summary(self) -> dict:
        self._automatic = self._results.copy()
        return {
            "generation": self._generation,
            "rows": [self._row(i) for i in range(len(self._results))],
            "points": len(self._index.points) if self._index else 0,
        }

    def _row(self, row_id: int) -> dict:
        result = self._results[row_id]
        meta, match = result.metadata, result.match
        original = None
        if meta.gps_latitude is not None and meta.gps_longitude is not None:
            original = [meta.gps_latitude, meta.gps_longitude]
            if not (-90 <= original[0] <= 90 and -180 <= original[1] <= 180):
                original = None
        return {
            "id": row_id,
            "name": meta.path.name,
            "capture": _time(meta.captured_at),
            "utc": _time(result.corrected_utc),
            "tag": meta.time_tag or "",
            "original": original,
            "hasLocation": meta.has_location or original is not None,
            "cleared": row_id in self._cleared,
            "position": _position(match),
            "automatic": _position(self._automatic[row_id].match),
            "altitude": match.altitude if match else None,
            "method": match.method if match else "",
            "confidence": match.confidence if match else "",
            "detail": match.detail if match else "",
            "status": _diagnostic(result.status),
            "written": row_id in self._written,
        }

    def _check_id(self, row_id: int, *, modifying: bool = False) -> int:
        if type(row_id) is not int or not 0 <= row_id < len(self._results):
            raise GeotagError("所选图片无效，请重新选择。")
        if modifying:
            if row_id in self._written:
                raise GeotagError("图片已写入，请重新分析后再修改。")
            if self._results[row_id].match is None:
                raise GeotagError("所选图片未匹配到坐标。")
        return row_id

    def _edit(self, row_id: int, position: list[float] | None) -> dict:
        self._check_id(row_id, modifying=True)
        result = self._automatic[row_id]
        if position is not None:
            if (
                not isinstance(position, list)
                or len(position) != 2
                or not all(type(value) in (int, float) for value in position)
            ):
                raise GeotagError("请指定有效的经纬度。")
            result = result.with_location(*position)
        self._results[row_id] = result
        return {"row": self._row(row_id)}

    def _clear_location(self, row_id: int, backup: bool) -> dict:
        """Erase exactly one reviewed photo, even if there is no matching track."""
        row_id = self._check_id(row_id)
        result = self._results[row_id]
        meta = result.metadata
        if not self._row(row_id)["hasLocation"]:
            raise GeotagError("照片中没有可清除的定位信息。")
        if meta.version is None:
            raise GeotagError("无法核对照片版本，请重新读取。")
        update = self.exiftool.clear_location(
            meta.path, create_backup=backup, expected_version=meta.version
        )
        clean = replace(
            meta,
            gps_latitude=None,
            gps_longitude=None,
            gps_altitude=None,
            has_location=False,
            version=update.version if isinstance(update, LocationUpdate) else None,
        )
        # Retire the old proposal as well, so a subsequent Write All cannot
        # put the location straight back or expose it on the map.
        row = PhotoResult(clean, None, None, "已清除定位，重新分析后可再次匹配。")
        self._results[row_id] = self._automatic[row_id] = row
        self._written.discard(row_id)
        self._cleared.add(row_id)
        return {"row": self._row(row_id)}

    def _write(self, ids: list[int], backup: bool) -> dict:
        if not isinstance(ids, list) or not ids:
            raise GeotagError("请先选择要写入的图片。")
        # Reject the entire request before touching files if any ID is invalid.
        by_path = {}
        for row_id in ids:
            self._check_id(row_id, modifying=True)
            by_path[self._results[row_id].metadata.path] = row_id
        if len(by_path) != len(ids):
            raise GeotagError("同一张图片不能重复写入。")

        report = write_photos(
            [self._results[i] for i in ids], self.exiftool, create_backup=backup
        )
        succeeded = [by_path[path] for path in report.succeeded]
        self._written.update(succeeded)
        for row_id in succeeded:
            result = self._results[row_id]
            match = result.match
            assert match is not None
            meta = replace(
                result.metadata,
                gps_latitude=match.latitude,
                gps_longitude=match.longitude,
                gps_altitude=match.altitude,
                has_location=True,
                version=report.versions.get(result.metadata.path),
            )
            self._results[row_id] = replace(result, metadata=meta)
        return {
            "succeeded": succeeded,
            "failed": [
                {"id": by_path[path], "error": _diagnostic(message)}
                for path, message in report.failed.items()
            ],
        }
