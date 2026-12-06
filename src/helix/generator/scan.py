"""A scanned copy of a printed page: rotation, noise, blur and JPEG compression (ADR-0007).

The page is drawn from the same text rows the native PDF prints, so no PDF rasterizer is
needed. Every random choice comes from the caller's seeded `random.Random`, and the noise is
built from its bytes (not Pillow's unseeded generator), so the same seed gives the same file.
The result is an image-only PDF, like a scanner's output: it has no text layer.
"""

import io
import random
import time
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from helix.generator.boleto import Row

_DPI = 100
_PAGE_POINTS = (595, 842)
_SCALE = _DPI / 72
_FIXED_DATE = time.gmtime(1767225600)  # 2026-01-01T00:00:00Z


@dataclass(frozen=True)
class ScanResult:
    pdf: bytes
    rotation: float  # degrees, counter-clockwise
    noise: float  # share of the noise layer blended in, 0..1
    blur: float  # Gaussian radius in pixels
    jpeg_quality: int


def scan_rows(rows: list[Row], rng: random.Random) -> ScanResult:
    width, height = (round(v * _SCALE) for v in _PAGE_POINTS)
    page = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(page)
    for x, y, size, text in rows:
        font = ImageFont.load_default(size=size * _SCALE)
        draw.text((x * _SCALE, (_PAGE_POINTS[1] - y - size) * _SCALE), text, fill=0, font=font)
    rotation = round(rng.uniform(-3.0, 3.0), 2)
    noise = round(rng.uniform(0.05, 0.15), 3)
    blur = round(rng.uniform(0.3, 1.0), 2)
    quality = rng.randint(40, 75)
    page = page.rotate(rotation, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=255)
    grain = Image.frombytes("L", page.size, rng.randbytes(width * height))
    page = Image.blend(page, grain, noise).filter(ImageFilter.GaussianBlur(blur))
    jpeg = io.BytesIO()
    page.save(jpeg, "JPEG", quality=quality)
    out = io.BytesIO()
    Image.open(jpeg).save(
        out, "PDF", resolution=_DPI, creationDate=_FIXED_DATE, modDate=_FIXED_DATE
    )
    return ScanResult(out.getvalue(), rotation, noise, blur, quality)
