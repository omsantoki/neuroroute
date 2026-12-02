"""Generate the image and audio files used by the multimodal benchmark items.

    uv run python -m benchmark.datasets.media

Images are drawn with Pillow; audio is synthesized with the macOS `say` command
(skipped elsewhere, in which case those items stay placeholders).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
MEDIA_DIR = ROOT / "benchmark" / "media"

RECEIPT_LINES = [("Coffee", "3.50"), ("Bagel", "2.25"), ("Orange juice", "4.00")]
RECEIPT_TOTAL = "9.75"
SIGN_TEXT = ["PLATFORM 9", "Trains to OXFORD", "Departs every 20 min"]
CHART_VALUES = [("Q1", 14), ("Q2", 31), ("Q3", 22), ("Q4", 17)]

AUDIO_CLIPS = {
    "meeting.wav": "Please book the meeting room for Thursday at three p.m.",
    "caller.wav": "Hello, I am calling from Lisbon about my delayed order.",
    "revenue.wav": "Our quarterly revenue grew by twelve percent compared with last year.",
}


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def receipt(path: Path) -> None:
    image = Image.new("RGB", (520, 420), "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 30), "CORNER CAFE", fill="black", font=_font(32))
    y = 100
    for item, price in RECEIPT_LINES:
        draw.text((40, y), item, fill="black", font=_font(26))
        draw.text((380, y), f"${price}", fill="black", font=_font(26))
        y += 50
    draw.line((40, y + 5, 480, y + 5), fill="black", width=2)
    draw.text((40, y + 25), "TOTAL", fill="black", font=_font(30))
    draw.text((370, y + 25), f"${RECEIPT_TOTAL}", fill="black", font=_font(30))
    image.save(path)


def sign(path: Path) -> None:
    image = Image.new("RGB", (640, 320), (20, 60, 140))
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(SIGN_TEXT):
        draw.text((40, 40 + i * 85), line, fill="white", font=_font(48 if i < 2 else 32))
    image.save(path)


def bar_chart(path: Path) -> None:
    image = Image.new("RGB", (640, 420), "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 20), "Units sold per quarter", fill="black", font=_font(26))
    base, scale = 360, 8
    draw.line((60, base, 600, base), fill="black", width=2)
    for i, (label, value) in enumerate(CHART_VALUES):
        x = 100 + i * 125
        draw.rectangle((x, base - value * scale, x + 70, base), fill=(37, 125, 224))
        draw.text((x + 15, base + 10), label, fill="black", font=_font(22))
        draw.text((x + 15, base - value * scale - 30), str(value), fill="black", font=_font(22))
    image.save(path)


def audio(path: Path, text: str) -> bool:
    if shutil.which("say") is None:
        return False
    subprocess.run(
        ["say", "-o", str(path), "--data-format=LEI16@16000", text], check=True, timeout=60
    )
    return True


def generate(media_dir: Path = MEDIA_DIR) -> list[Path]:
    media_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, draw in (("receipt.png", receipt), ("sign.png", sign), ("chart.png", bar_chart)):
        draw(media_dir / name)
        written.append(media_dir / name)
    for name, text in AUDIO_CLIPS.items():
        if audio(media_dir / name, text):
            written.append(media_dir / name)
    return written


if __name__ == "__main__":
    for path in generate():
        print(path.relative_to(ROOT), path.stat().st_size, "bytes")
