"""Match capture times against timed positions without crossing track segments."""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta, timezone
from itertools import accumulate
from operator import attrgetter

from .models import GeoMatch, GeotagError, MatchSettings, TrackPoint

_time = attrgetter("time")
_EXACT_TOLERANCE_SECONDS = 0.001


def _utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("匹配时间必须包含时区。")
    return value.astimezone(timezone.utc)


def _confidence(seconds: float, high: float, medium: float) -> str:
    if seconds <= high:
        return "高"
    return "中" if seconds <= medium else "低"


def _point_match(point: TrackPoint, target: datetime, distance: float) -> GeoMatch:
    exact = distance < _EXACT_TOLERANCE_SECONDS
    return GeoMatch(
        latitude=point.latitude,
        longitude=point.longitude,
        altitude=point.altitude,
        gps_time=target,
        method="精确" if exact else "最近点",
        confidence=_confidence(distance, high=10, medium=60),
        time_distance_seconds=0.0 if exact else distance,
        track_gap_seconds=0.0 if exact else None,
        detail=("照片时间与轨迹点完全一致" if exact else f"使用距离照片时间最近的轨迹点，相差 {distance:.1f} 秒"),
    )


def _interpolate(
    before: TrackPoint, after: TrackPoint, target: datetime, gap: float
) -> GeoMatch:
    elapsed = (target - before.time).total_seconds()
    ratio = elapsed / gap
    # Take the shorter path across the ±180° meridian.
    delta = (after.longitude - before.longitude + 180) % 360 - 180
    longitude = (before.longitude + delta * ratio + 180) % 360 - 180
    if before.altitude is None:
        altitude = after.altitude
    elif after.altitude is None:
        altitude = before.altitude
    else:
        altitude = (1 - ratio) * before.altitude + ratio * after.altitude

    return GeoMatch(
        latitude=before.latitude + ratio * (after.latitude - before.latitude),
        longitude=longitude,
        altitude=altitude,
        gps_time=target,
        method="插值",
        confidence=_confidence(gap, high=60, medium=300),
        time_distance_seconds=min(elapsed, (after.time - target).total_seconds()),
        track_gap_seconds=gap,
        detail=f"在相邻轨迹点之间按时间插值；轨迹点间隔 {gap:.1f} 秒",
    )


class TrackIndex:
    """Index all points for nearest lookup and individual segments for interpolation."""

    def __init__(self, points: Sequence[TrackPoint]) -> None:
        if not points:
            raise GeotagError("无法为零个轨迹点建立索引。")
        self.points = sorted(points, key=_time)
        grouped: dict[str, list[TrackPoint]] = {}
        for point in self.points:
            grouped.setdefault(point.track_id, []).append(point)

        # Insertion order already sorts segments by start. Running maxima let us
        # skip old segments even when one track is nested inside another.
        self._segments = list(grouped.values())
        self._starts = [segment[0].time for segment in self._segments]
        self._latest_ends = list(
            accumulate((segment[-1].time for segment in self._segments), max)
        )

    def _overlapping(
        self, start: datetime, end: datetime
    ) -> Iterator[list[TrackPoint]]:
        left = bisect_left(self._latest_ends, start)
        right = bisect_right(self._starts, end)
        for index in range(left, right):
            segment = self._segments[index]
            if segment[-1].time >= start:
                yield segment

    def nearby_segments(
        self,
        center_utc: datetime,
        *,
        window_seconds: float = 900,
        max_points_per_segment: int = 800,
    ) -> list[list[TrackPoint]]:
        """Return bounded track slices for a map preview around one photo."""

        if not math.isfinite(window_seconds) or window_seconds < 0:
            raise ValueError("轨迹预览时间范围必须是非负有限值。")
        if max_points_per_segment < 1:
            raise ValueError("每段的预览点数必须大于零。")
        center = _utc(center_utc)
        window = timedelta(seconds=window_seconds)
        start, end = center - window, center + window
        nearby: list[list[TrackPoint]] = []
        limit = max_points_per_segment
        for segment in self._overlapping(start, end):
            left = bisect_left(segment, start, key=_time)
            right = bisect_right(segment, end, key=_time)
            count = right - left
            if count == 0:
                continue
            if count <= limit:
                nearby.append(segment[left:right])
            elif limit == 1:
                nearby.append([segment[left]])
            else:
                # Include both endpoints without first copying the entire slice.
                nearby.append(
                    [
                        segment[left + i * (count - 1) // (limit - 1)]
                        for i in range(limit)
                    ]
                )
        return nearby

    def _interpolations(self, target: datetime, max_gap: float) -> Iterator[GeoMatch]:
        for segment in self._overlapping(target, target):
            index = bisect_left(segment, target, key=_time)
            if 0 < index < len(segment):
                before, after = segment[index - 1], segment[index]
                gap = (after.time - before.time).total_seconds()
                if 0 < gap <= max_gap:
                    yield _interpolate(before, after, target, gap)

    def match(self, photo_utc: datetime, settings: MatchSettings) -> GeoMatch | None:
        """Prefer exact hits, then the tightest valid bracket, then a nearby point."""

        target = _utc(photo_utc)
        index = bisect_left(self.points, target, key=_time)
        neighbors = self.points[max(0, index - 1) : index + 1]
        nearest = min(neighbors, key=lambda point: abs(point.time - target))
        distance = abs((nearest.time - target).total_seconds())
        if distance < _EXACT_TOLERANCE_SECONDS:
            return _point_match(nearest, target, distance)

        best = min(
            self._interpolations(target, settings.max_interpolation_gap_seconds),
            key=attrgetter("track_gap_seconds", "time_distance_seconds"),
            default=None,
        )
        if best is not None:
            return best
        if distance <= settings.max_nearest_delta_seconds:
            return _point_match(nearest, target, distance)
        return None
