#!/usr/bin/env python3
"""Look book and variety check.

Renders one still of every format in every look (a 14 x 4 sheet you can pick
templates from), then measures how different the posts would look:

  looks     mean pairwise colour difference (CIE76 delta E on 27x48
            thumbnails) between the 14 looks, per format
  baseline  the same measure for one look across 14 different pieces,
            which is how the feed would vary with a single template

A just-noticeable difference is about 2.3; the check passes when the
closest pair of looks in every format is further apart than the median
pair of the single-template baseline.

  python3 social/lookbook.py --out social/out/lookbook
"""

from __future__ import annotations

import argparse
import itertools
import shutil
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image, ImageDraw  # noqa: E402

from pianoreel.core import load_data, piece_by_id, workdir, font  # noqa: E402
from pianoreel.formats import chord, fairy, learn, quiz  # noqa: E402
from pianoreel.looks import LOOKS  # noqa: E402
from pianoreel.qa import look_distance  # noqa: E402

SAMPLES = [
    ("quiz", quiz, "beethoven_fur_elise", "countdown", 7.0),
    ("chord", chord, "moonlight-neapolitan", "keys", None),
    ("learn", learn, "beethoven_fur_elise", "split", None),
    ("fairy", fairy, "beethoven_fur_elise", "low", None),
]


def still(mod, item, lk, layout, at, work, seed=3):
    target = item if mod is chord else piece_by_id(item)
    plan = mod.build(target, lk, layout, mod.HOOKS[0], seed, work)
    draw = plan["factory"](*plan["args"])
    return draw(at if at is not None else plan.get("cover_at", 1.0))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="social/out/lookbook")
    args = ap.parse_args()
    out = Path(args.out)
    (out / "stills").mkdir(parents=True, exist_ok=True)
    work = workdir()
    tw, th = 216, 384
    sheet = Image.new("RGB", (tw * len(LOOKS), th * len(SAMPLES) + 60),
                      (12, 12, 14))
    d = ImageDraw.Draw(sheet)
    lines = []
    worst_looks = []
    try:
        for row, (name, mod, item, layout, at) in enumerate(SAMPLES):
            paths = []
            for col, (lname, lk) in enumerate(LOOKS.items()):
                img = still(mod, item, lk, layout, at, work)
                p = out / "stills" / f"{name}_{lname}.jpg"
                img.save(p, quality=90)
                paths.append(p)
                sheet.paste(img.resize((tw, th)), (col * tw, 60 + row * th))
                if row == 0:
                    d.text((col * tw + 10, 18), lk.label, fill=(230, 230, 230),
                           font=font("Inter-500.ttf", 22))
            ds = [look_distance(a, b) for a, b in itertools.combinations(paths, 2)]
            worst_looks.append(min(ds))
            lines.append(f"{name:6s} looks:    min {min(ds):5.1f}  median "
                         f"{statistics.median(ds):5.1f}  max {max(ds):5.1f}")
        # Baseline: one template (velvet-gold, countdown) over 14 pieces.
        ids = [p["id"] for p in load_data()["pieces"]][:len(LOOKS)]
        base = []
        for pid in ids:
            img = still(quiz, pid, LOOKS["velvet-gold"], "countdown", 7.0, work)
            p = out / "stills" / f"baseline_{pid}.jpg"
            img.save(p, quality=90)
            base.append(p)
        bd = [look_distance(a, b) for a, b in itertools.combinations(base, 2)]
        lines.append(f"one template over 14 pieces: min {min(bd):5.1f}  "
                     f"median {statistics.median(bd):5.1f}  max {max(bd):5.1f}")
        ok = min(worst_looks) > statistics.median(bd)
        lines.append("RESULT " + ("PASS" if ok else "FAIL") +
                     f": closest pair of looks ({min(worst_looks):.1f}) vs "
                     f"single-template median ({statistics.median(bd):.1f})")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    sheet.save(out / "lookbook.jpg", quality=88)
    (out / "variety.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
