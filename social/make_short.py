#!/usr/bin/env python3
"""Render one vertical piano short in any of the four formats and any look.

  python3 social/make_short.py --auto --log            # what the daily job runs
  python3 social/make_short.py --format quiz --item beethoven_fur_elise
  python3 social/make_short.py --format chord --item moonlight-neapolitan \\
      --look nocturne --layout split
  python3 social/make_short.py --list                  # formats, looks, layouts

Each run writes final.mp4, cover.jpg, caption.txt, rights.json, plan.json,
contact.jpg and report.txt, and exits 1 if any QA check fails.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pianoreel import schedule  # noqa: E402
from pianoreel.core import (FPS, ROOT, encode, load_data, piece_by_id,  # noqa: E402
                            tools_present, workdir)
import importlib  # noqa: E402
from pianoreel.looks import LOOKS  # noqa: E402
from pianoreel.qa import qa  # noqa: E402

FORMATS = {name: importlib.import_module(f"pianoreel.formats.{name}")
           for name in ("quiz", "chord", "learn", "fairy")
           if (Path(__file__).parent / f"pianoreel/formats/{name}.py").exists()}
POSTS_CSV = ROOT / "social/posts.csv"
TAGS = {
    "quiz": "#guessthesong #musicquiz",
    "chord": "#musictheory #harmony",
    "learn": "#pianotutorial #learnpiano",
    "fairy": "#pianomusic #relaxingmusic",
}


def caption(fmt: str, mod, plan: dict, piece: dict) -> str:
    composer = piece["composer"]["en"]
    tag = "".join(ch for ch in composer.split()[-1].lower() if ch.isalpha())
    return (f"{plan['caption_hook']}\n\n"
            f"{composer}: {piece['title']['en']}\n\n"
            "MIDI performance data by Bernd Krueger, piano-midi.de, licensed "
            "CC BY-SA 3.0 DE (creativecommons.org/licenses/by-sa/3.0/de). "
            "This video is shared under the same licence.\n\n"
            f"#classicalmusic #piano #{tag} {TAGS[fmt]}\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", choices=list(FORMATS))
    ap.add_argument("--item", help="piece id, or chord moment id")
    ap.add_argument("--look", choices=list(LOOKS))
    ap.add_argument("--layout")
    ap.add_argument("--hook", type=int)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--auto", action="store_true",
                    help="pick format, item, look, layout and hook from "
                         "posts.csv so nothing repeats too soon")
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--out")
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    if args.list:
        for name, mod in FORMATS.items():
            print(f"{name}: layouts {', '.join(mod.LAYOUTS)}; "
                  f"{len(mod.HOOKS)} hooks; {len(mod.items())} items")
        print("looks:", ", ".join(LOOKS))
        return 0
    tools_present()
    rows = schedule.history(POSTS_CSV)
    fmt = args.format or (schedule.next_format(rows) if args.auto else None)
    if not fmt:
        sys.exit("give --format, or --auto")
    mod = FORMATS[fmt]
    pick = schedule.choose(fmt, mod.items(), list(LOOKS), mod.LAYOUTS,
                           mod.HOOKS, rows, args.date)
    item = args.item or pick["item"]
    look = args.look or pick["look"]
    layout = args.layout or pick["layout"]
    hook = args.hook if args.hook is not None else pick["hook"]
    seed = args.seed if args.seed is not None else pick["seed"]
    if layout not in mod.LAYOUTS:
        sys.exit(f"{fmt} layouts: {', '.join(mod.LAYOUTS)}")
    if item not in mod.items():
        sys.exit(f"unknown {fmt} item {item}")

    piece = mod.piece_for(item) if hasattr(mod, "piece_for") else \
        piece_by_id(item)
    slug = f"{args.date}_{fmt}_{item}"
    out = Path(args.out) if args.out else ROOT / "social/out" / slug
    out.mkdir(parents=True, exist_ok=True)
    work = workdir()
    try:
        plan = mod.build(item if fmt == "chord" else piece, LOOKS[look],
                         layout, mod.HOOKS[hook % len(mod.HOOKS)], seed, work)
        n_frames = int(round(plan["total"] * FPS))
        encode(plan["factory"], plan["args"], n_frames, plan["wav"], out,
               cover_at=plan.get("cover_at", 0.0))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    ok, lines = qa(out, plan["total"], plan["sync"], plan["crop"],
                   plan.get("dur_range", (16, 30)))
    data = load_data()
    meta = {"format": fmt, "item": item, "look": look, "layout": layout,
            "hook": hook, "seed": seed, **plan["info"]}
    (out / "plan.json").write_text(json.dumps(meta, indent=2) + "\n")
    (out / "caption.txt").write_text(caption(fmt, mod, plan, piece),
                                     encoding="utf-8")
    (out / "rights.json").write_text(json.dumps({
        "title": piece["title"]["en"], "composer": piece["composer"]["en"],
        "composition": "public domain",
        "performance_data": data["credit"],
        "derivative_midi": f"web/public/playback/{piece['id']}.mid",
        "soundfont": "GeneralUser GS (GeneralUser GS License v2.0, "
                     "no attribution required)",
        "fonts": "SIL Open Font License 1.1 (social/pianoreel/fonts)",
        **plan.get("rights", {}),
        "attribution_required": True,
        "share_alike": True,
        "retrieved": args.date,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report = [f"format {fmt}", f"item {item}", f"look {look}",
              f"layout {layout}", f"render {json.dumps(plan['info'])}",
              *lines, "RESULT " + ("PASS" if ok else "FAIL")]
    (out / "report.txt").write_text("\n".join(report) + "\n")
    print("\n".join(report))
    print(f"out {out}")
    if ok and args.log:
        schedule.log(POSTS_CSV, {"date": args.date, "slug": slug,
                                 "format": fmt, "item": item, "look": look,
                                 "layout": layout, "hook": hook})
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
