"""Read GPX and CSV tracks, keeping their time axes independent."""

from __future__ import annotations

import csv
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .gpx import iter_gpx_points, parse_altitude
from .models import GeotagError, TrackPoint

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_REQUIRED = ("timestamp", "longitude", "latitude")


def _timestamp(text: str) -> datetime:
    # Accept fractional Unix seconds and milliseconds without a camera time zone.
    value = float(text)
    if abs(value) >= 100_000_000_000:
        value /= 1000
    return _EPOCH + timedelta(seconds=value)


def _csv_points(path: Path) -> Iterator[TrackPoint]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        records = csv.reader(source, strict=True, skipinitialspace=True)
        header = next((row for row in records if row), [])
        fields = [name.strip().lower() for name in header]
        for name in (*_REQUIRED, "altitude", "deleted"):
            if fields.count(name) > 1:
                raise GeotagError(f"CSV 文件 {path.name} 中有重复的 {name} 列。")
        if not all(name in fields for name in _REQUIRED):
            raise GeotagError(f"CSV 文件 {path.name} 需要 timestamp、longitude、latitude 三列。")

        time, lon, lat = (fields.index(name) for name in _REQUIRED)
        alt = fields.index("altitude") if "altitude" in fields else None
        deleted = fields.index("deleted") if "deleted" in fields else None
        track_id = f"{path}#1"
        for row in records:
            try:
                if deleted is not None:
                    flag = row[deleted].strip().lower()
                    if flag and flag != "false" and float(flag) != 0:
                        continue
                elevation = row[alt] if alt is not None and alt < len(row) else None
                yield TrackPoint(
                    time=_timestamp(row[time]),
                    latitude=float(row[lat]),
                    longitude=float(row[lon]),
                    altitude=parse_altitude(elevation),
                    track_id=track_id,
                )
            except (IndexError, ValueError, OverflowError):
                # Invalid fixes do not invalidate the rest of an export.
                continue


def _read_csv(path: Path) -> Iterator[TrackPoint]:
    try:
        yield from _csv_points(path)
    except UnicodeDecodeError as exc:
        raise GeotagError(f"无法读取 {path.name}，请将 CSV 另存为 UTF-8 编码。") from exc
    except csv.Error as exc:
        raise GeotagError(f"CSV 文件 {path.name} 格式错误，请检查分隔符和引号。") from exc
    except OSError as exc:
        raise GeotagError(f"无法读取 CSV 文件 {path.name}，请检查路径及权限。") from exc


def load_track_files(paths: Iterable[Path | str]) -> list[TrackPoint]:
    """Return valid points from any mix of GPX and CSV files, in UTC order."""
    points: list[TrackPoint] = []
    for raw_path in paths:
        path = Path(raw_path).expanduser().resolve()
        suffix = path.suffix.lower()
        if suffix == ".gpx":
            points.extend(iter_gpx_points(path))
        elif suffix == ".csv":
            points.extend(_read_csv(path))
        else:
            raise GeotagError(f"不支持的轨迹文件 {path.name}，请选择 GPX 或 CSV。")
    if not points:
        raise GeotagError("所选文件中没有有效轨迹点，请检查时间、经纬度和删除标记。")
    points.sort(key=lambda point: point.time)
    return points
