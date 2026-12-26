"""Translate between ExifTool's JSON/command-line formats and PicLocate's models."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Sequence

from .preview import PREVIEW_TAGS, embedded_jpeg
from .models import (
    FileVersion,
    GeoMatch,
    GeotagError,
    ImageMetadata,
    validate_coordinates,
)

_DATE_TAGS = (
    ("DateTimeOriginal", "SubSecTimeOriginal", "OffsetTimeOriginal"),
    ("CreateDate", "SubSecTimeDigitized", "OffsetTimeDigitized"),
    ("ModifyDate", "SubSecTime", "OffsetTime"),
)
_GPS_TAGS = (
    "GPSLatitude",
    "GPSLatitudeRef",
    "GPSLongitude",
    "GPSLongitudeRef",
    "GPSAltitude",
    "GPSAltitudeRef",
)
# Keep the read, erase and verification scopes identical. ExifTool's broad
# Location group also contains author contact fields unrelated to the shot.
_LOCATION_TAGS = (
    "GPS:All",
    "XMP:GPS*",
    "XMP:Latitude",
    "XMP:Longitude",
    "XMP:LocationCreated",
    "XMP:LocationShown",
    "XMP:Location",
    "XMP:ShotLocation",
    "XMP:City",
    "XMP:State",
    "XMP:Country",
    "XMP:CountryCode",
    "IPTC:City",
    "IPTC:Sub-location",
    "IPTC:Province-State",
    "IPTC:Country-PrimaryLocationCode",
    "IPTC:Country-PrimaryLocationName",
    "IPTC:ContentLocationCode",
    "IPTC:ContentLocationName",
    "QuickTime:GPSCoordinates",
    "QuickTime:Location*",
)
_LOCATION_NAMES = {tag.split(":")[1] for tag in _LOCATION_TAGS}


def _has_location(item: dict) -> bool:
    return any(
        key.startswith(("GPS", "Location")) or key in _LOCATION_NAMES for key in item
    )


_DATE_PATTERN = re.compile(
    r"(\d{4}):(\d{2}):(\d{2})[ T]"
    r"(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?"
    r"(?:\s*(Z|[+-]\d{2}:?\d{2}))?"
)
_BATCH_SIZE = 64  # Keep file lists below typical OS command-line length limits.


def _parse_time(value: str, subsecond: str | None, offset: str | None) -> datetime:
    """Return a naive time only when the photograph has no explicit offset."""
    match = _DATE_PATTERN.fullmatch(value.strip())
    if not match:
        raise ValueError(f"无法识别时间格式：{value}")

    fraction = match[7] or (subsecond or "").strip()
    microseconds = int((fraction + "000000")[:6]) if fraction.isdigit() else 0
    zone = None
    offset = match[8] or (offset or "").strip()
    if offset == "Z":
        zone = timezone.utc
    elif offset:
        parts = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", offset)
        if not parts or int(parts[2]) > 23 or int(parts[3]) > 59:
            raise ValueError(f"无效的 EXIF 时区偏移：{offset}")
        delta = timedelta(hours=int(parts[2]), minutes=int(parts[3]))
        zone = timezone(delta if parts[1] == "+" else -delta)

    return datetime(
        *(int(part) for part in match.groups()[:6]),
        microsecond=microseconds,
        tzinfo=zone,
    )


def parse_exif_datetime(
    value: str,
    *,
    subsecond: str | None = None,
    offset: str | None = None,
    assumed_timezone: tzinfo,
) -> datetime:
    captured = _parse_time(value, subsecond, offset)
    return captured.replace(tzinfo=captured.tzinfo or assumed_timezone)


def _gps_value(item: dict, tag: str, negative_ref: str) -> float | None:
    try:
        value = float(item[tag])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value):
        return None
    # ExifTool may return a signed composite value or magnitude + EXIF reference.
    if str(item.get(f"{tag}Ref", "")).upper() == negative_ref:
        return -abs(value)
    return value


def _metadata(
    path: Path, item: dict | None, version: FileVersion | None
) -> ImageMetadata:
    if not item or item.get("Error"):
        error = str(item["Error"]) if item else "图片不存在或无法读取"
        return ImageMetadata(path, None, None, error=error, version=version)

    captured = time_tag = error = None
    for date_tag, sub_tag, offset_tag in _DATE_TAGS:
        if not item.get(date_tag):
            continue
        try:
            captured = _parse_time(
                str(item[date_tag]),
                str(item.get(sub_tag) or ""),
                str(item.get(offset_tag) or ""),
            )
        except ValueError as exc:
            error = str(exc)
            continue
        time_tag = date_tag
        error = None
        break

    explicit = captured is not None and captured.tzinfo is not None
    if captured is not None and not explicit:
        # Preserve the original wall clock until analysis applies the camera zone.
        captured = captured.replace(tzinfo=timezone.utc)
    return ImageMetadata(
        path=path,
        captured_at=captured,
        time_tag=time_tag,
        has_explicit_timezone=explicit,
        gps_latitude=_gps_value(item, "GPSLatitude", "S"),
        gps_longitude=_gps_value(item, "GPSLongitude", "W"),
        gps_altitude=_gps_value(item, "GPSAltitude", "1"),
        has_location=_has_location(item),
        error=error,
        version=version,
    )


def _gps_arguments(match: GeoMatch) -> list[str]:
    try:
        validate_coordinates(match.latitude, match.longitude)
    except ValueError as exc:
        raise GeotagError(str(exc)) from exc
    if match.gps_time.utcoffset() is None:
        raise GeotagError("GPS 时间需要包含时区。")

    utc_time = match.gps_time.astimezone(timezone.utc)
    arguments = [
        "-overwrite_original_in_place",
        "-P",
        f"-GPSLatitude={abs(match.latitude):.10f}",
        f"-GPSLatitudeRef={'N' if match.latitude >= 0 else 'S'}",
        f"-GPSLongitude={abs(match.longitude):.10f}",
        f"-GPSLongitudeRef={'E' if match.longitude >= 0 else 'W'}",
        f"-GPSDateStamp={utc_time:%Y:%m:%d}",
        f"-GPSTimeStamp={utc_time:%H:%M:%S.%f}",
        "-GPSMapDatum=WGS-84",
        "-GPSStatus#=A",
    ]
    if match.altitude is None:
        # A height from an earlier location would describe the wrong position.
        arguments.extend(["-GPSAltitude=", "-GPSAltitudeRef="])
    elif math.isfinite(match.altitude):
        arguments.extend(
            [
                f"-GPSAltitude={abs(match.altitude):.3f}",
                f"-GPSAltitudeRef#={'0' if match.altitude >= 0 else '1'}",
            ]
        )
    else:
        raise GeotagError("海拔必须是有限数值。")
    return arguments


def _copy_photo(source: Path, destination: Path) -> None:
    if sys.platform != "darwin":
        shutil.copy2(source, destination)
        return
    # macOS shutil.copy2 drops extended attributes such as Finder tags.
    result = subprocess.run(
        ["/bin/cp", "-p", source, destination],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if result.returncode or result.stderr.strip():
        raise GeotagError(f"无法完整复制图片 {source.name}：{result.stderr.strip()}")


def _check_version(target: Path, expected: FileVersion | None) -> os.stat_result:
    current = target.stat()
    if expected is not None and FileVersion.from_stat(current) != expected:
        raise GeotagError(f"原图已变更，请重新分析：{target.name}")
    return current


def _sync_file(path: Path) -> None:
    with path.open("r+b") as staged:
        os.fsync(staged.fileno())


def _backup_path(target: Path) -> Path:
    backup = target.with_name(f"{target.name}.locate-backup")
    if backup.is_symlink() or (
        backup.exists() and (not backup.is_file() or not backup.stat().st_size)
    ):
        raise GeotagError(f"备份路径不可用，请检查：{backup}")
    return backup


def _backup_once(target: Path, working_directory: Path) -> Path:
    backup = _backup_path(target)
    try:
        # Reserve the filename. An interrupted copy must not appear to be valid.
        backup.touch(exist_ok=False)
    except FileExistsError:
        return _backup_path(target)

    try:
        staged = working_directory / backup.name
        _copy_photo(target, staged)
        _sync_file(staged)
        staged.replace(backup)
    except BaseException:
        backup.unlink(missing_ok=True)
        raise
    return backup


class LocationUpdate(tuple[Path | None, str]):
    """Keep (backup, output) unpacking while identifying the verified file."""

    version: FileVersion

    def __new__(cls, backup: Path | None, output: str, version: FileVersion):
        update = super().__new__(cls, (backup, output))
        update.version = version
        return update

    def __getnewargs__(self):
        return (*self, self.version)


class ExifTool:
    """ExifTool subprocess adapter. No process runs until a method is called."""

    def __init__(self, command: Sequence[str] | None = None):
        self.command = list(command or self.find_command())

    @staticmethod
    def find_command() -> list[str]:
        configured = os.environ.get("LOCATE_EXIFTOOL")
        if configured:
            path = Path(configured).expanduser()
            if not path.is_file():
                raise GeotagError(f"LOCATE_EXIFTOOL 指定的文件不存在：{path}")
            path = path.resolve()
            if path.suffix.lower() == ".exe" or os.access(path, os.X_OK):
                return [str(path)]
            return [shutil.which("perl") or "perl", str(path)]

        bundle = getattr(sys, "_MEIPASS", None)
        if bundle:
            vendor = Path(bundle) / "vendor"
            if os.name == "nt" and (vendor / "exiftool.exe").is_file():
                return [str(vendor / "exiftool.exe")]
            if (vendor / "exiftool").is_file():
                return ["/usr/bin/perl", str(vendor / "exiftool")]

        system_tool = shutil.which("exiftool")
        if system_tool:
            return [system_tool]

        vendor = Path(__file__).resolve().parent.parent / "vendor"
        if os.name == "nt":
            executables = sorted(vendor.rglob("exiftool*.exe"))
            if executables:
                return [str(executables[-1])]
        scripts = sorted(vendor.glob("Image-ExifTool-*/exiftool"))
        if scripts:
            perl = shutil.which("perl")
            if not perl:
                raise GeotagError("找到项目内 ExifTool，但系统没有 Perl 解释器。")
            return [perl, str(scripts[-1])]
        raise GeotagError("没有找到 ExifTool。请安装 ExifTool，或设置 LOCATE_EXIFTOOL。")

    def _run(
        self, arguments: Sequence[str], *, timeout: int = 180
    ) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(
                [*self.command, *arguments],
                check=False,
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GeotagError(f"ExifTool 执行失败：{exc}") from exc

    def version(self) -> str:
        completed = self._run(["-ver"], timeout=20)
        if completed.returncode != 0:
            raise GeotagError(completed.stderr.strip() or "ExifTool 无法启动。")
        return completed.stdout.strip()

    def read_preview(self, path: Path) -> bytes:
        """Read only the requested photo's embedded JPEGs in one ExifTool call."""
        try:
            result = self._run(
                [
                    "-j",
                    "-n",
                    "-b",
                    "-a",
                    "-G4",
                    "-charset",
                    "filename=UTF8",
                    "-Orientation",
                    *(f"-{tag}" for tag in PREVIEW_TAGS),
                    str(path.resolve()),
                ],
                timeout=20,
            )
            record = json.loads(result.stdout)[0]
            if not isinstance(record, dict):
                raise ValueError
        except (GeotagError, ValueError, IndexError, KeyError, TypeError, OSError):
            raise GeotagError("无法读取照片的内嵌预览。") from None
        return embedded_jpeg(record)

    def read_metadata(self, paths: Sequence[Path | str]) -> list[ImageMetadata]:
        """Return one result per requested path, preserving order and duplicates."""
        resolved = [Path(path).expanduser().resolve() for path in paths]
        versions = {}
        for path in dict.fromkeys(resolved):
            try:
                info = path.stat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                versions[path] = FileVersion.from_stat(info)

        records = {}
        files = list(versions)
        for start in range(0, len(files), _BATCH_SIZE):
            batch = files[start : start + _BATCH_SIZE]
            records.update(self._read_batch(batch))

        return [
            _metadata(path, records.get(path), versions.get(path)) for path in resolved
        ]

    def _read_batch(
        self, paths: Sequence[Path], *, verify: bool = False
    ) -> dict[Path, dict]:
        integrity = (
            [
                "-api",
                "ImageHashType=SHA256",
                "-ImageDataHash",
                "-FileType",
                "-ImageWidth",
                "-ImageHeight",
                "-Orientation",
                "-Error",
            ]
            if verify
            else []
        )
        completed = self._run(
            [
                "-j",
                "-n",
                "-struct",
                *integrity,
                "-charset",
                "filename=UTF8",
                *(f"-{tag}" for group in _DATE_TAGS for tag in group),
                *(f"-{tag}" for tag in _LOCATION_TAGS),
                *(f"-{tag}" for tag in _GPS_TAGS),
                *map(str, paths),
            ]
        )
        if completed.returncode != 0 and verify:
            raise GeotagError("无法回读照片进行校验，原图未替换。")
        if completed.returncode != 0 and not completed.stdout.strip():
            raise GeotagError(completed.stderr.strip() or "ExifTool 未能读取所选图片。")
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise GeotagError(f"ExifTool 返回了无效 JSON：{exc}") from exc
        if not isinstance(payload, list):
            raise GeotagError("ExifTool 返回的元数据格式错误。")

        records = {}
        for item in payload:
            if not isinstance(item, dict) or not isinstance(
                item.get("SourceFile"), str
            ):
                raise GeotagError("ExifTool 返回的元数据缺少文件名。")
            path = Path(item["SourceFile"]).resolve()
            if path in paths:
                records[path] = item
        return records

    def write_gps(
        self,
        path: Path | str,
        match: GeoMatch,
        *,
        create_backup: bool = True,
        expected_version: FileVersion | None = None,
    ) -> LocationUpdate:
        if not isinstance(match, GeoMatch):
            raise GeotagError("请先选择有效的匹配结果。")
        return self._update_location(
            path, match, create_backup=create_backup, expected_version=expected_version
        )

    def clear_location(
        self,
        path: Path | str,
        *,
        create_backup: bool = True,
        expected_version: FileVersion | None = None,
    ) -> LocationUpdate:
        """Remove only the supported embedded location tags from a single photo."""
        return self._update_location(
            path, None, create_backup=create_backup, expected_version=expected_version
        )

    def _verify_update(
        self, target: Path, working: Path, match: GeoMatch | None, create_backup: bool
    ) -> None:
        records = self._read_batch([target, working], verify=True)
        before, after = records.get(target), records.get(working)
        if not before or not after or before.get("Error") or after.get("Error"):
            raise GeotagError("无法校验照片，原图未替换。")
        unchanged = (
            "FileType",
            "ImageWidth",
            "ImageHeight",
            "Orientation",
            "DateTimeOriginal",
            "CreateDate",
            "ImageDataHash",
        )
        if not before.get("FileType") or any(
            before.get(k) != after.get(k) for k in unchanged
        ):
            raise GeotagError("图像数据或拍摄信息校验未通过，原图未替换。")
        if not create_backup and not re.fullmatch(
            r"[0-9a-fA-F]{64}", str(before.get("ImageDataHash"))
        ):
            raise GeotagError("无法校验此格式的图像数据。请启用备份后重试。")
        if match is None:
            if not _has_location(before):
                raise GeotagError("没有检测到可清除的定位信息，原图未替换。")
            if _has_location(after):
                raise GeotagError("定位信息未能完全清除，原图未替换。")
            return
        verified = _metadata(working, after, None)
        if (
            verified.gps_latitude is None
            or verified.gps_longitude is None
            or abs(verified.gps_latitude - match.latitude) > 1e-5
            or abs(verified.gps_longitude - match.longitude) > 1e-5
        ):
            raise GeotagError("写入后 GPS 校验未通过，原图未替换。")

    def _update_location(
        self,
        path: Path | str,
        match: GeoMatch | None,
        *,
        create_backup: bool,
        expected_version: FileVersion | None,
    ) -> LocationUpdate:
        """Verify a working copy before replacing the original on the same volume."""
        if type(create_backup) is not bool:
            raise GeotagError("备份选项无效。")
        target = Path(path).expanduser().resolve()
        if not target.is_file():
            raise GeotagError(f"图片不存在：{target}")
        if not os.access(target, os.W_OK):
            raise GeotagError(f"图片不可写：{target}")
        arguments = (
            _gps_arguments(match)
            if match is not None
            else [
                "-overwrite_original_in_place",
                "-P",
                *(f"-{tag}=" for tag in _LOCATION_TAGS),
            ]
        )
        try:
            original = _check_version(target, expected_version)
            if create_backup:
                _backup_path(target)
            version = FileVersion.from_stat(original)
            with tempfile.TemporaryDirectory(
                prefix=".locate-", dir=target.parent
            ) as folder:
                working = Path(folder) / target.name
                _copy_photo(target, working)
                completed = self._run([*arguments, str(working)])
                output = "\n".join(
                    part.strip()
                    for part in (completed.stdout, completed.stderr)
                    if part.strip()
                )
                if completed.returncode != 0:
                    raise GeotagError(output or f"ExifTool 未能更新：{target.name}")

                self._verify_update(target, working, match, create_backup)
                # ExifTool -P can round the mtime to a whole second.
                os.utime(working, ns=(original.st_atime_ns, original.st_mtime_ns))
                _sync_file(working)
                backup = None
                if create_backup:
                    _check_version(target, version)
                    backup = _backup_once(target, working.parent)
                # The destination may be replaced by another app immediately
                # after the rename. Trust only the file we verified ourselves.
                updated = FileVersion.from_stat(working.stat())
                _check_version(target, version)
                working.replace(target)
                return LocationUpdate(backup, output, updated)
        except OSError as exc:
            raise GeotagError(f"无法保存图片 {target.name}：{exc}") from exc
