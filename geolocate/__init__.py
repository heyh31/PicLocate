"""Match GPX and CSV tracks to photos and write GPS metadata without loading Tk."""

__version__ = "0.2.0"

from .exif import ExifTool, parse_exif_datetime
from .gpx import load_gpx_files
from .matching import TrackIndex
from .models import (
    GeoMatch,
    GeotagError,
    ImageMetadata,
    MatchSettings,
    PhotoResult,
    TrackPoint,
)
from .tracks import load_track_files
from .workflow import WriteReport, analyze_files, analyze_photos, write_photos

__all__ = [
    "ExifTool",
    "GeoMatch",
    "GeotagError",
    "ImageMetadata",
    "MatchSettings",
    "PhotoResult",
    "TrackIndex",
    "TrackPoint",
    "WriteReport",
    "analyze_files",
    "analyze_photos",
    "load_gpx_files",
    "load_track_files",
    "parse_exif_datetime",
    "write_photos",
]
