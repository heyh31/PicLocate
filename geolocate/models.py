"""Shared data types for track matching and geotagging."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path


TRACK_EXTENSIONS = frozenset({".gpx", ".csv"})

RAW_EXTENSIONS = frozenset(
    {
        ".3fr",
        ".arw",
        ".cr2",
        ".cr3",
        ".dng",
        ".erf",
        ".iiq",
        ".kdc",
        ".nef",
        ".nrw",
        ".orf",
        ".pef",
        ".raf",
        ".raw",
        ".rw2",
        ".rwl",
        ".sr2",
        ".srw",
        ".x3f",
    }
)

IMAGE_EXTENSIONS = RAW_EXTENSIONS | {
    ".avif",
    ".bmp",
    ".gif",
    ".heic",
    ".heif",
    ".jp2",
    ".jpeg",
    ".jpg",
    ".jxl",
    ".png",
    ".psd",
    ".tif",
    ".tiff",
    ".webp",
}


def validate_coordinates(latitude: float, longitude: float) -> None:
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("纬度必须在 ±90° 以内，经度必须在 ±180° 以内。")


class GeotagError(RuntimeError):
    """A recoverable error that can be presented directly to the user."""


@dataclass(frozen=True, slots=True)
class TrackPoint:
    time: datetime
    latitude: float
    longitude: float
    altitude: float | None
    track_id: str

    def __post_init__(self) -> None:
        validate_coordinates(self.latitude, self.longitude)
        if self.altitude is not None and not math.isfinite(self.altitude):
            raise ValueError("海拔必须是有限数值。")
        if self.time.utcoffset() is None:
            raise ValueError("轨迹点时间必须包含时区。")
        if self.time.tzinfo is not timezone.utc:
            object.__setattr__(self, "time", self.time.astimezone(timezone.utc))


@dataclass(frozen=True, slots=True)
class FileVersion:
    """Identity and modification stamp captured before reading the EXIF data."""

    device: int
    inode: int
    size: int
    modified_ns: int

    @classmethod
    def from_stat(cls, stat: os.stat_result) -> FileVersion:
        return cls(stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)


@dataclass(frozen=True, slots=True)
class ImageMetadata:
    path: Path
    captured_at: datetime | None
    time_tag: str | None
    has_explicit_timezone: bool = False
    gps_latitude: float | None = None
    gps_longitude: float | None = None
    gps_altitude: float | None = None
    error: str | None = None
    version: FileVersion | None = None
    has_location: bool = False


@dataclass(frozen=True, slots=True)
class MatchSettings:
    timezone_name: str = "Asia/Shanghai"
    camera_offset_seconds: float = 0.0
    max_interpolation_gap_seconds: float = 600.0
    max_nearest_delta_seconds: float = 120.0

    def __post_init__(self) -> None:
        values = (
            self.camera_offset_seconds,
            self.max_interpolation_gap_seconds,
            self.max_nearest_delta_seconds,
        )
        if not all(math.isfinite(value) for value in values):
            raise GeotagError("时间校正和匹配阈值必须是有限数值。")
        if (
            self.max_interpolation_gap_seconds <= 0
            or self.max_nearest_delta_seconds < 0
        ):
            raise GeotagError("最大插值间隔必须大于 0，最近点容差不能小于 0。")


@dataclass(frozen=True, slots=True)
class GeoMatch:
    latitude: float
    longitude: float
    altitude: float | None
    gps_time: datetime
    method: str
    confidence: str
    time_distance_seconds: float
    track_gap_seconds: float | None
    detail: str


@dataclass(frozen=True, slots=True)
class PhotoResult:
    metadata: ImageMetadata
    corrected_utc: datetime | None
    match: GeoMatch | None
    status: str

    def with_location(self, latitude: float, longitude: float) -> PhotoResult:
        """Create a manual override, preserving the original preview for reset."""
        if self.match is None:
            raise GeotagError("这张图片目前没有可校准的坐标。")
        validate_coordinates(latitude, longitude)
        edited = replace(
            self.match,
            latitude=latitude,
            longitude=longitude,
            method="手动",
            confidence="手动",
            detail="已在地图中手动调整最终写入位置",
        )
        return replace(self, match=edited, status="手动修正")
