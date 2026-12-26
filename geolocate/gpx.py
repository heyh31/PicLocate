"""Stream timed GPX track points, retaining segment boundaries."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path

from .models import GeotagError, TrackPoint


def _parse_time(text: str) -> datetime:
    value = text.strip()
    if value[10:11] not in ("T", " "):
        # fromisoformat also accepts bare dates, which would imply midnight.
        raise ValueError("GPX 时间缺少时分秒")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    if value[19:20] == ".":
        # Python 3.10's fromisoformat only accepts 3 or 6 fractional digits.
        value = re.sub(r"(?<=\.)\d+", lambda m: m[0][:6].ljust(6, "0"), value, count=1)
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def parse_altitude(text: str | None) -> float | None:
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _parse_point(element: ET.Element, track_id: str) -> TrackPoint | None:
    time_text = None
    altitude_text = None
    for child in element:
        name = child.tag.rsplit("}", 1)[-1]
        if name == "time":
            time_text = child.text
        elif name == "ele":
            altitude_text = child.text
    if not time_text:
        return None
    try:
        return TrackPoint(
            time=_parse_time(time_text),
            latitude=float(element.attrib["lat"]),
            longitude=float(element.attrib["lon"]),
            altitude=parse_altitude(altitude_text),
            track_id=track_id,
        )
    except (KeyError, ValueError, OverflowError):
        # A broken sample should not make the rest of the track unusable.
        return None


def _iter_points(path: Path) -> Iterator[TrackPoint]:
    parents: list[ET.Element] = []
    segment_number = 0
    track_id = None
    with path.open("rb") as source:
        for event, element in ET.iterparse(source, events=("start", "end")):
            name = element.tag.rsplit("}", 1)[-1]
            if name in ("trk", "trkseg"):
                # Also isolate runs of unsegmented points in non-standard files.
                track_id = None
            if event == "start":
                parents.append(element)
                continue

            parents.pop()
            if name == "trkpt":
                if track_id is None:
                    segment_number += 1
                    track_id = f"{path}#{segment_number}"
                point = _parse_point(element, track_id)
                if point is not None:
                    yield point

            # Keep time/ele until trkpt closes. Removing completed subtrees,
            # unlike clear() alone, also releases their entries in the parent.
            if parents and name not in ("time", "ele"):
                parents[-1].remove(element)


def iter_gpx_points(path: Path) -> Iterator[TrackPoint]:
    """Read one track file while reporting malformed XML as a user-facing error."""
    try:
        yield from _iter_points(path)
    except FileNotFoundError as exc:
        raise GeotagError(f"GPX 文件不存在：{path}") from exc
    except OSError as exc:
        raise GeotagError(f"无法读取 GPX 文件：{path}\n{exc}") from exc
    except (ET.ParseError, LookupError, ValueError) as exc:
        raise GeotagError(f"GPX XML 无法解析：{path}\n{exc}") from exc


def load_gpx_files(paths: Iterable[Path | str]) -> list[TrackPoint]:
    """Return all usable track points from the supplied files in UTC order."""

    points: list[TrackPoint] = []
    for raw_path in paths:
        path = Path(raw_path).expanduser().resolve()
        points.extend(iter_gpx_points(path))

    if not points:
        raise GeotagError("所选 GPX 中没有包含有效时间和坐标的轨迹点。")
    points.sort(key=lambda point: point.time)
    return points
