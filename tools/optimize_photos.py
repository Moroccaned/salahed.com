#!/usr/bin/env python3
"""Dev-only: turn the owner's original photographs into the web copies the site publishes.

    python tools/optimize_photos.py <folder of originals>

For every <name>.jpg|png|webp in the folder that content/photos.json lists (as <name>.webp), writes
photos/<name>.webp at the original size and photos/<name>-560.webp for grids. Never upscales.
All metadata (EXIF, GPS, ICC comments) is dropped: only pixels are written. Needs Pillow.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
QUALITY_FULL, QUALITY_GRID, GRID_W = 86, 80, 560


def main(src: Path) -> None:
    listed = {Path(p["file"]).stem for p in json.loads((ROOT / "content" / "photos.json").read_text(encoding="utf-8"))["photos"]}
    out = ROOT / "photos"
    out.mkdir(exist_ok=True)
    for f in sorted(src.iterdir()):
        if f.stem not in listed or f.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            continue
        with Image.open(f) as im:
            px = Image.new("RGB", im.size)            # a fresh image: no EXIF, GPS or other metadata carries over
            px.paste(im.convert("RGB"))
        px.save(out / f"{f.stem}.webp", "WEBP", quality=QUALITY_FULL, method=6)
        if px.width > GRID_W:
            px.resize((GRID_W, round(px.height * GRID_W / px.width)), Image.LANCZOS).save(
                out / f"{f.stem}-560.webp", "WEBP", quality=QUALITY_GRID, method=6)
        else:
            px.save(out / f"{f.stem}-560.webp", "WEBP", quality=QUALITY_GRID, method=6)
        a, b = f.stat().st_size, (out / f"{f.stem}.webp").stat().st_size
        print(f"{f.stem:24} {px.width}x{px.height}  {a // 1024:>4} KB -> {b // 1024:>4} KB")
    missing = listed - {p.stem for p in out.glob("*.webp") if not p.stem.endswith("-560")}
    if missing:
        sys.exit(f"no original found for: {', '.join(sorted(missing))}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
