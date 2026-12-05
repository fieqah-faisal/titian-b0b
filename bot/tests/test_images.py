"""Tests for image processing (correctness properties 3, 4)."""

import base64
from io import BytesIO

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from PIL import Image

from titian_bot.images import MAX_B64_CHARS, MAX_SIDE, ImageError, to_stored_image


def _make_image(width, height, mode, seed):
    """Build an image full of random noise so it resists JPEG compression."""
    img = Image.new(mode, (width, height))
    rng = seed
    pixels = []
    count = width * height
    for _ in range(count):
        rng = (1103515245 * rng + 12345) & 0x7FFFFFFF
        if mode in ("RGB", "RGBA"):
            pixels.append((rng & 255, (rng >> 8) & 255, (rng >> 16) & 255) + ((255,) if mode == "RGBA" else ()))
        else:  # "L" or "P"
            pixels.append(rng & 255)
    img.putdata(pixels)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    width=st.integers(min_value=1, max_value=1600),
    height=st.integers(min_value=1, max_value=1600),
    mode=st.sampled_from(["RGB", "RGBA", "L", "P"]),
    seed=st.integers(min_value=1, max_value=2**31 - 1),
)
def test_stored_image_within_bounds(width, height, mode, seed):
    raw = _make_image(width, height, mode, seed)
    b64 = to_stored_image(raw)

    assert len(b64) < MAX_B64_CHARS

    decoded = base64.b64decode(b64)
    out = Image.open(BytesIO(decoded))
    assert out.format == "JPEG"
    assert max(out.size) <= MAX_SIDE


@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    side=st.integers(min_value=1, max_value=MAX_SIDE),
    seed=st.integers(min_value=1, max_value=2**31 - 1),
)
def test_small_images_are_not_upscaled(side, seed):
    raw = _make_image(side, side, "RGB", seed)
    b64 = to_stored_image(raw)
    out = Image.open(BytesIO(base64.b64decode(b64)))
    assert out.size == (side, side)


def test_invalid_bytes_raise_image_error():
    with pytest.raises(ImageError):
        to_stored_image(b"not an image")
