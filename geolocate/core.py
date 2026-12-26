"""Compatibility imports for code written against the original geolocate.core."""

from . import (
    ExifTool,
    GeoMatch,
    GeotagError,
    ImageMetadata,
    MatchSettings,
    PhotoResult,
    TrackIndex,
    TrackPoint,
    analyze_photos,
    load_gpx_files,
    load_track_files,
    parse_exif_datetime,
)
from .models import IMAGE_EXTENSIONS

__all__ = [
    "IMAGE_EXTENSIONS",
    "ExifTool",
    "GeoMatch",
    "GeotagError",
    "ImageMetadata",
    "MatchSettings",
    "PhotoResult",
    "TrackIndex",
    "TrackPoint",
    "analyze_photos",
    "load_gpx_files",
    "load_track_files",
    "parse_exif_datetime",
]
