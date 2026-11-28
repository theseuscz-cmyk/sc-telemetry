"""Uloží ikonu aplikace (stejná jako v liště) jako .ico pro exe a instalátor."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw


def draw(size: int) -> Image.Image:
    s = size / 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2 * s, 2 * s, 62 * s, 62 * s), fill="#0aac23")
    w = max(1, round(5 * s))
    d.ellipse((20 * s, 20 * s, 44 * s, 44 * s), outline="white", width=w)
    for x1, y1, x2, y2 in ((14, 14, 22, 22), (50, 14, 42, 22), (14, 50, 22, 42), (50, 50, 42, 42)):
        d.line((x1 * s, y1 * s, x2 * s, y2 * s), fill="white", width=w)
    return img


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    draw(256).save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
