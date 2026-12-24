"""Generate PWA icons at runtime so no binary assets live in Git."""

from functools import lru_cache
from io import BytesIO

GREEN = (0, 123, 98)
WHITE = (255, 255, 255)


@lru_cache(maxsize=8)
def icon_png(size, maskable=False):
    """Return PNG bytes for a map-pin icon at ``size`` pixels."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (size, size), GREEN)
    draw = ImageDraw.Draw(image)
    pad = size * (0.22 if maskable else 0.14)
    cx, cy, radius = size / 2, size * 0.42, size * 0.26
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=WHITE)
    draw.polygon(
        [
            (cx - radius * 0.72, cy + radius * 0.55),
            (cx + radius * 0.72, cy + radius * 0.55),
            (cx, size - pad),
        ],
        fill=WHITE,
    )
    bar_width = size * 0.055
    for index, height in enumerate([0.16, 0.24, 0.13]):
        x = cx + (index - 1) * size * 0.11 - bar_width / 2
        draw.rectangle(
            [x, cy + size * 0.10 - size * height, x + bar_width, cy + size * 0.10],
            fill=GREEN,
        )
    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
