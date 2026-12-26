"""Read a camera's embedded JPEG without copying or modifying the RAW file."""

from __future__ import annotations

import base64
import binascii
import struct

from .models import GeotagError

PREVIEW_TAGS = (
    "JpgFromRaw",
    "JpgFromRaw2",
    "PreviewImage",
    "PreviewImage1",
    "PreviewImage2",
    "OtherImage",
    "EmbeddedImage",
    "FullSizeImage",
    "ThumbnailImage",
)


def _jpeg(data: bytes, orientation: int | None) -> tuple[int, bytes]:
    """Read dimensions from JPEG frame headers, never from EXIF thumbnail fields."""
    if not data.startswith(b"\xff\xd8"):
        return 0, b""
    pos = 2
    area = 0
    headers = []
    # Only walk length-prefixed markers before the first scan.
    while pos + 4 <= len(data) and data[pos] == 0xFF:
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        length = int.from_bytes(data[pos + 2 : pos + 4], "big")
        end = pos + 2 + length
        if length < 2 or end > len(data):
            break
        if marker == 0xDA:
            if not area:
                break
            if orientation is None:
                return area, data
            # Camera previews often omit rotation. Supply only the RAW's orientation
            # to the platform decoder, replacing any conflicting preview EXIF.
            tiff = b"II*\0\x08\0\0\0" + struct.pack(
                "<HHHIH2xI", 1, 0x112, 3, 1, orientation, 0
            )
            app1 = b"Exif\0\0" + tiff
            header = b"\xff\xd8\xff\xe1" + struct.pack(">H", len(app1) + 2)
            return area, b"".join([header, app1, *headers, data[pos:]])
        if marker in (0xC0, 0xC1, 0xC2) and length >= 8:
            height, width = struct.unpack_from(">HH", data, pos + 5)
            area = height * width
        if not (marker == 0xE1 and data.startswith(b"Exif\0\0", pos + 4)):
            headers.append(data[pos:end])
        pos = end
    return 0, b""


def embedded_jpeg(record: dict) -> bytes:
    """Pick the largest frame, including duplicate tags from different IFDs."""
    orientation = record.get(":Orientation", record.get("Orientation"))
    if type(orientation) is not int or not 1 <= orientation <= 8:
        orientation = None
    best_area, best = 0, b""
    for key, value in record.items():
        if key.rsplit(":", 1)[-1] not in PREVIEW_TAGS:
            continue
        if not isinstance(value, str) or not value.startswith("base64:"):
            continue
        try:
            decoded = base64.b64decode(value[7:], validate=True)
        except (binascii.Error, ValueError):
            continue
        area, jpeg = _jpeg(decoded, orientation)
        if area > best_area:
            best_area, best = area, jpeg
    if not best:
        raise GeotagError("照片中没有可用的 JPEG 预览。")
    return best
