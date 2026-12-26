"""Photo analysis and confirmed writes, independent of the desktop UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta, timezone
from pathlib import Path
from typing import Iterable, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .exif import ExifTool, LocationUpdate
from .matching import TrackIndex
from .models import FileVersion, GeotagError, ImageMetadata, MatchSettings, PhotoResult
from .tracks import load_track_files


def _camera_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise GeotagError(f"找不到相机时区 {name!r}，请检查时区名称和系统时区数据。") from exc


def _analyze_photo(
    metadata: ImageMetadata,
    track_index: TrackIndex,
    settings: MatchSettings,
    camera_zone: ZoneInfo,
) -> PhotoResult:
    captured = metadata.captured_at
    if captured is None or metadata.error:
        return PhotoResult(metadata, None, None, metadata.error or "没有可用的拍摄时间")

    try:
        local = captured + timedelta(seconds=settings.camera_offset_seconds)
        if not metadata.has_explicit_timezone:
            local = local.replace(tzinfo=camera_zone)
            # A wall clock during a DST fold or gap cannot identify a unique instant.
            if local.utcoffset() != local.replace(fold=1).utcoffset():
                return PhotoResult(metadata, None, None, "处于时区切换时段，请确认拍摄时的 UTC 偏移")
        corrected = local.astimezone(timezone.utc)
    except OverflowError:
        return PhotoResult(metadata, None, None, "校正后的拍摄时间超出范围")

    match = track_index.match(corrected, settings)
    status = f"{match.method} / 可信度{match.confidence}" if match else "未匹配：附近没有满足阈值的轨迹点"
    return PhotoResult(metadata, corrected, match, status)


def analyze_photos(
    paths: Sequence[Path | str],
    track_index: TrackIndex,
    settings: MatchSettings,
    exiftool: ExifTool,
) -> list[PhotoResult]:
    """Preview locations without modifying any files. Reuse the index across batches."""
    zone = _camera_zone(settings.timezone_name)
    return [
        _analyze_photo(metadata, track_index, settings, zone)
        for metadata in exiftool.read_metadata(paths)
    ]


def analyze_files(
    photos: Sequence[Path | str],
    tracks: Sequence[Path | str],
    settings: MatchSettings,
    exiftool: ExifTool,
) -> tuple[list[PhotoResult], TrackIndex]:
    """Return both the preview and the index needed for manual map adjustments."""
    if not photos or not tracks:
        raise GeotagError("请先选择至少一张图片和一个 GPX 或 CSV 轨迹文件。")
    index = TrackIndex(load_track_files(tracks))
    return analyze_photos(photos, index, settings, exiftool), index


@dataclass
class WriteReport:
    succeeded: list[Path] = field(default_factory=list)
    failed: dict[Path, str] = field(default_factory=dict)
    versions: dict[Path, FileVersion] = field(default_factory=dict)


def write_photos(
    results: Iterable[PhotoResult], exiftool: ExifTool, *, create_backup: bool = True
) -> WriteReport:
    """Write only matched photos. One failed file must not abort the batch."""
    report = WriteReport()
    for result in results:
        if result.match is None:
            continue
        path = result.metadata.path
        try:
            update = exiftool.write_gps(
                path,
                result.match,
                create_backup=create_backup,
                expected_version=result.metadata.version,
            )
        except (GeotagError, OSError) as exc:
            report.failed[path] = str(exc)
        else:
            report.succeeded.append(path)
            if isinstance(update, LocationUpdate):
                report.versions[path] = update.version
    return report
