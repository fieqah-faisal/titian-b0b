"""Turn a raw Telegram photo into a small JPEG stored as base64.

Pure function: no network, no Firestore. The output is a base64 string with no
data-URI prefix, decodable to a JPEG whose longest side is at most 800 px and
whose byte size is under 900 KB.

The 900 KB cap is applied to the base64 string, not the JPEG bytes. Firestore
limits a document to 1 MiB, and base64 inflates bytes by ~4/3, so capping the
encoded string keeps the whole document safely under the limit.
"""

from __future__ import annotations

import base64
from io import BytesIO

from PIL import Image, ImageOps

MAX_SIDE = 800
MAX_B64_CHARS = 921_600  # 900 * 1024, measured on the base64 string
_QUALITIES = (85, 75, 65, 55, 45, 35)


class ImageError(Exception):
    """Raised when a photo cannot be decoded or converted."""


def _encode_jpeg(img: Image.Image, quality: int) -> bytes:
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def to_stored_image(raw: bytes) -> str:
    """Convert raw image bytes to a base64 JPEG string within the size cap.

    Raises:
        ImageError: if the bytes cannot be opened or converted.
    """
    try:
        img = Image.open(BytesIO(raw))
        img = ImageOps.exif_transpose(img)  # respect phone orientation
        img = img.convert("RGB")  # drop alpha/palette so JPEG can encode
    except Exception as exc:  # Pillow raises a variety of errors
        raise ImageError(f"cannot open image: {exc}") from exc

    # Scale down so the longest side is <= MAX_SIDE. thumbnail never upscales,
    # so images already within bounds keep their dimensions.
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)

    try:
        jpeg = _best_fit(img)
    except Exception as exc:
        raise ImageError(f"cannot encode image: {exc}") from exc

    return base64.b64encode(jpeg).decode("ascii")


def _best_fit(img: Image.Image) -> bytes:
    """Return JPEG bytes whose base64 length is under the cap.

    Lowers quality first; if the lowest quality is still too big, halves the
    dimensions and retries. The dimension loop always terminates because the
    image shrinks toward 1x1.
    """
    current = img
    while True:
        for quality in _QUALITIES:
            jpeg = _encode_jpeg(current, quality)
            if _b64_len(jpeg) < MAX_B64_CHARS:
                return jpeg

        w, h = current.size
        if w <= 1 and h <= 1:
            # Cannot shrink further; return the smallest we produced.
            return jpeg
        current = current.resize((max(1, w // 2), max(1, h // 2)), Image.LANCZOS)


def _b64_len(data: bytes) -> int:
    # Length of base64 output without actually encoding: 4 chars per 3 bytes.
    return 4 * ((len(data) + 2) // 3)
