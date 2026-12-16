"""Original CC0 demo illustrations. Each random scene belongs to one split."""

import csv
from hashlib import sha256
from pathlib import Path
from random import Random

from PIL import Image, ImageDraw

DATASET = "illustrations-v1"
LABELS = ("road_damage", "garbage", "water_leakage", "streetlight")
SPLITS = {"train": 80, "validation": 20, "test": 20}


def draw_scene(category, seed):
    rng = Random(seed)
    grey = rng.randint(115, 195)
    image = Image.new("RGB", (96, 96), (grey, grey + 4, grey + 7))
    draw = ImageDraw.Draw(image)
    for _ in range(240):
        shade = grey + rng.randint(-45, 45)
        draw.point((rng.randrange(96), rng.randrange(96)), (shade,) * 3)

    x, y = rng.randint(31, 65), rng.randint(36, 59)
    dark = rng.choice(["#28303a", "#423837", "#222624"])
    if category == "road_damage":
        for top in range(0, 96, 32):
            draw.rectangle((8, top, 11, top + 16), fill="#ddd9b0")
        for _ in range(8):
            dx, dy = rng.randint(-12, 12), rng.randint(-6, 6)
            draw.ellipse((x + dx - 10, y + dy - 6, x + dx + 10, y + dy + 6), dark)
        draw.line(
            [(x, y), (x + 15, y + 13), (x + 9, y + 23), (x + 25, y + 30)], dark, 2
        )
    elif category == "garbage":
        colour = rng.choice(["#30734c", "#305670", "#534778"])
        draw.rectangle((x - 14, y - 12, x + 14, y + 21), colour, dark)
        draw.rectangle((x - 18, y - 15, x + 18, y - 10), dark)
        for _ in range(16):
            a, b = x + rng.randint(-25, 23), y + rng.randint(12, 25)
            draw.rectangle(
                (a, b, a + 6, b + 4), rng.choice([dark, "#faf5d2", "#df8041"])
            )
    elif category == "water_leakage":
        draw.line([(0, y - 18), (x, y - 18), (x, y - 8)], dark, 9, joint="curve")
        water = rng.choice(["#207bb8", "#6dc4ce", "#3b83bc"])
        draw.line((x, y - 7, x, y + 16), water, rng.randint(2, 5))
        draw.ellipse((x - 22, y + 12, x + 22, y + 24), water)
        draw.arc((x - 10, y + 14, x + 10, y + 20), 5, 170, "white")
    elif category == "streetlight":
        height = rng.randint(9, 24)
        draw.line([(x, 96), (x, height), (x + 18, height)], dark, 5)
        draw.ellipse((x + 9, height - 4, x + 27, height + 6), dark)
        draw.rectangle((x - 6, 80, x + 6, 96), dark)
    else:
        raise ValueError("Unknown demo category")
    if rng.random() < 0.5:
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return image.rotate(rng.randint(-12, 12), fillcolor=(grey, grey + 4, grey + 7))


def make_dataset(root):
    root = Path(root) / DATASET
    rows = []
    seen = set()
    for split, count in SPLITS.items():
        for label in LABELS:
            folder = root / split / label
            folder.mkdir(parents=True, exist_ok=True)
            for index in range(count):
                source = f"{DATASET}-{split}-{label}-{index}"
                path = folder / f"{index:03}.png"
                image = draw_scene(label, source)
                image.save(path)
                digest = sha256(path.read_bytes()).hexdigest()
                if digest in seen:
                    raise ValueError("Repeated demo image")
                seen.add(digest)
                rows.append(
                    (path.relative_to(root), label, split, source, digest, "CC0-1.0")
                )
    with (root / "manifest.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["path", "label", "split", "source", "sha256", "license"])
        writer.writerows(rows)
    return root
