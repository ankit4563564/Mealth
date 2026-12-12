"""Synthetic test documents (no real patient data)."""

from __future__ import annotations

import hashlib
import io

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_pdf(lines: list[str], *, pages: int = 1) -> bytes:
    """A digital PDF with real text."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    for page in range(pages):
        y = 800
        for line in lines:
            pdf.setFont("Helvetica", 11)
            pdf.drawString(50, y, line)
            y -= 18
        if pages > 1:
            pdf.drawString(50, 40, f"Page {page + 1} of {pages}")
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def text_image(lines: list[str], *, fmt: str = "PNG", rotate: float = 0.0, size: int = 28) -> bytes:
    """A 'photo' of a printed page: text rendered into an image."""
    width, height = 1240, 120 + len(lines) * (size + 18)
    image = Image.new("RGB", (width, max(height, 400)), "white")
    draw = ImageDraw.Draw(image)
    font = _font(size)
    y = 60
    for line in lines:
        draw.text((60, y), line, fill="black", font=font)
        y += size + 18
    if rotate:
        image = image.rotate(rotate, expand=True, fillcolor="white")
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, quality=92)
    return buffer.getvalue()


def scanned_pdf(lines: list[str]) -> bytes:
    """A PDF containing only an image of text (like a scanner produces)."""
    png = Image.open(io.BytesIO(text_image(lines)))
    buffer = io.BytesIO()
    png.convert("RGB").save(buffer, format="PDF", resolution=150)
    return buffer.getvalue()
