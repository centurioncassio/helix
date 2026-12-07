"""A scanned copy of a printed page: rotation, noise, blur and JPEG compression (ADR-0007).

A boleto page is drawn from the same text rows the native PDF prints; a DANFE is a
brazilfiscalreport PDF, so it is rasterized with pypdfium2 first. Every random choice comes
from the caller's seeded `random.Random`, and the noise is built from its bytes (not Pillow's
unseeded generator), so the same seed gives the same file.
The result is an image-only PDF, like a scanner's output: it has no text layer.
"""

import io
import random
import time
from collections.abc import Sequence
from dataclasses import dataclass

import pypdfium2 as pdfium  # type: ignore[import-untyped]  # ships no stubs or py.typed
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from helix.generator.boleto import Row

_DPI = 100
_DANFE_DPI = 150  # small print (access key) must stay legible to an AI reader
_PAGE_POINTS = (595, 842)
_SCALE = _DPI / 72
_FAINT_INK = 240  # on a 0-255 grey page: invisible to a reader, still in the pixels
_FIXED_DATE = time.gmtime(1767225600)  # 2026-01-01T00:00:00Z


@dataclass(frozen=True)
class ScanResult:
    pdf: bytes
    rotation: float  # degrees, counter-clockwise
    noise: float  # share of the noise layer blended in, 0..1
    blur: float  # Gaussian radius in pixels
    jpeg_quality: int


def scan_rows(rows: list[Row], rng: random.Random, faint: Sequence[Row] = ()) -> ScanResult:
    """Scan of `rows` in black; `faint` rows are near-white ink (hidden text, ADR-0012)."""
    width, height = (round(v * _SCALE) for v in _PAGE_POINTS)
    page = Image.new("L", (width, height), 255)
    _stamp(page, _SCALE, rows, faint)
    return _degrade([page], rng, _DPI)


def _stamp(page: Image.Image, scale: float, rows: Sequence[Row], faint: Sequence[Row]) -> None:
    draw = ImageDraw.Draw(page)
    for ink, group in ((0, rows), (_FAINT_INK, faint)):
        for x, y, size, text in group:
            font = ImageFont.load_default(size=size * scale)
            at = (x * scale, (_PAGE_POINTS[1] - y - size) * scale)
            draw.text(at, text, fill=ink, font=font)


def scan_pdf(
    pdf: bytes,
    rng: random.Random,
    dpi: int = _DANFE_DPI,
    extra: Sequence[Row] = (),
    faint: Sequence[Row] = (),
) -> ScanResult:
    """Scan of every page of `pdf`, rasterized at `dpi`; one set of effects for the document.

    `extra` rows are stamped in black and `faint` ones in near-white ink on the first page.
    """
    document = pdfium.PdfDocument(pdf)
    try:
        pages = [
            document[i].render(scale=dpi / 72, grayscale=True).to_pil().convert("L")
            for i in range(len(document))
        ]
    finally:
        document.close()
    _stamp(pages[0], dpi / 72, extra, faint)
    return _degrade(pages, rng, dpi)


def _degrade(pages: list[Image.Image], rng: random.Random, dpi: int) -> ScanResult:
    rotation = round(rng.uniform(-3.0, 3.0), 2)
    noise = round(rng.uniform(0.05, 0.15), 3)
    blur = round(rng.uniform(0.3, 1.0), 2)
    quality = rng.randint(40, 75)
    scanned: list[Image.Image] = []
    for page in pages:
        width, height = page.size
        page = page.rotate(rotation, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=255)
        grain = Image.frombytes("L", page.size, rng.randbytes(width * height))
        page = Image.blend(page, grain, noise).filter(ImageFilter.GaussianBlur(blur))
        jpeg = io.BytesIO()
        page.save(jpeg, "JPEG", quality=quality)
        scanned.append(Image.open(jpeg))
    out = io.BytesIO()
    scanned[0].save(
        out,
        "PDF",
        resolution=dpi,
        creationDate=_FIXED_DATE,
        modDate=_FIXED_DATE,
        save_all=True,
        append_images=scanned[1:],
    )
    return ScanResult(out.getvalue(), rotation, noise, blur, quality)
