"""Share-card images (1200 by 630 PNG) for link previews, drawn with Pillow.

Social sites show og:image next to the title; a plain card with the headline reads well at
thumbnail size. The font must cover Latvian and Cyrillic letters: DejaVu Sans in the Docker
image (fonts-dejavu-core), Arial on Windows for local runs. Without either, diacritics are
dropped rather than drawn as empty boxes.
"""

import io
import unicodedata
from functools import cache, lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1200, 630
BG_TOP, BG_BOTTOM = (11, 18, 32), (19, 40, 74)
ACCENT = (127, 209, 255)
PIN = (255, 179, 71)
TEXT = (230, 237, 247)
MUTED = (154, 167, 189)

_FONT_CANDIDATES = {
    True: (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/Library/Fonts/Arial Bold.ttf",
    ),
    False: (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/Library/Fonts/Arial.ttf",
    ),
}

type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont


@cache
def _font_path(bold: bool) -> str | None:
    return next((path for path in _FONT_CANDIDATES[bold] if Path(path).is_file()), None)


@lru_cache(maxsize=16)
def font(size: int, bold: bool = False) -> Font:
    path = _font_path(bold)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)


def _drawable(text: str) -> str:
    """Without a full font, drop accents (ā → a) instead of drawing empty boxes."""
    if _font_path(False):
        return text
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def wrap(draw: ImageDraw.ImageDraw, text: str, face: Font, width: int, max_lines: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=face) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and draw.textlength(last + "…", font=face) > width:
            last = last[:-1].rstrip()
        lines[-1] = last + "…"
    return lines


def _background() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BG_TOP)
    draw = ImageDraw.Draw(image)
    for y in range(HEIGHT):
        t = y / (HEIGHT - 1)
        colour = tuple(round(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM, strict=True))
        draw.line([(0, y), (WIDTH, y)], fill=colour)
    # A quiet globe on the right: a disc with a few lines of latitude and longitude.
    cx, cy, r = 1060, 470, 360
    draw.ellipse(
        (cx - r, cy - r, cx + r, cy + r), fill=(22, 52, 94), outline=(60, 110, 160), width=3
    )
    for k in range(1, 4):
        dy = r * k / 4
        half = (r * r - dy * dy) ** 0.5
        for sign in (-1, 1):
            draw.line(
                [(cx - half, cy + sign * dy), (cx + half, cy + sign * dy)],
                fill=(45, 90, 140),
                width=2,
            )
    for k in (1, 2, 3):
        w = r * k / 4
        draw.ellipse((cx - w, cy - r, cx + w, cy + r), outline=(45, 90, 140), width=2)
    draw.line([(cx, cy - r), (cx, cy + r)], fill=(45, 90, 140), width=2)
    draw.ellipse((cx - 130 - 16, cy - 120 - 16, cx - 130 + 16, cy - 120 + 16), fill=PIN)
    return image


def render_card(
    *,
    headline: str,
    meta: str,
    footer: str,
    label: str | None = None,
    brand: str = "lv-atlas",
) -> bytes:
    image = _background()
    draw = ImageDraw.Draw(image)
    left = 72
    draw.text((left, 56), brand, font=font(40, bold=True), fill=ACCENT)
    y = 150
    if label:
        face = font(26, bold=True)
        text = _drawable(label.upper())
        box = draw.textbbox((left, y), text, font=face)
        draw.rounded_rectangle(
            (box[0] - 14, box[1] - 8, box[2] + 14, box[3] + 8), radius=10, outline=PIN, width=3
        )
        draw.text((left, y), text, font=face, fill=PIN)
        y += 70
    face = font(58, bold=True)
    for line in wrap(draw, _drawable(headline), face, 760, 3 if label else 4):
        draw.text((left, y), line, font=face, fill=TEXT)
        y += 72
    draw.text((left, y + 16), _drawable(meta), font=font(30), fill=MUTED)
    draw.text((left, HEIGHT - 52), _drawable(footer), font=font(24), fill=MUTED)
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


@lru_cache(maxsize=128)
def cached_card(headline: str, meta: str, footer: str, label: str | None) -> bytes:
    """Cards are cached in memory by their text, so a changed story gets a fresh card."""
    return render_card(headline=headline, meta=meta, footer=footer, label=label)
