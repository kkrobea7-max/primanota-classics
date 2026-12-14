"""Choose what to post next so the feed never looks templated.

Rules, all read from social/posts.csv:
  - formats rotate: quiz -> chord -> learn -> fairy -> quiz ...
  - a look is not reused within the last 7 posts (any format), and the
    least-used look wins, so all 14 get used before any comes round twice
  - a layout is not reused within its format until the others have had a turn
  - a hook line is not reused within the last few posts of that format
  - an item (piece or chord moment) is not repeated until the list runs out
Ties break on a hash of the date, so a re-run on the same day gives the same
answer.
"""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
from pathlib import Path

FORMATS = ["quiz", "chord", "learn", "fairy"]
COLUMNS = ["date", "slug", "format", "item", "look", "layout", "hook",
           "platform", "url", "views_48h", "avg_watch_s", "completion",
           "comments"]


def history(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def _h(*parts) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest(), 16)


def _least_used(options: list[str], used: list[str], avoid: set[str],
                salt: str) -> str:
    count = Counter(used)
    pool = [o for o in options if o not in avoid] or list(options)
    return min(pool, key=lambda o: (count[o], _h(salt, o)))


def next_format(rows: list[dict]) -> str:
    if not rows:
        return FORMATS[0]
    last = rows[-1].get("format", "quiz")
    i = FORMATS.index(last) if last in FORMATS else -1
    return FORMATS[(i + 1) % len(FORMATS)]


def choose(fmt: str, items: list[str], looks: list[str], layouts: list[str],
           hooks: list[str], rows: list[dict], date: str) -> dict:
    mine = [r for r in rows if r.get("format") == fmt]
    recent_looks = {r.get("look") for r in rows[-7:]}
    look = _least_used(looks, [r.get("look") for r in rows], recent_looks,
                       date + fmt)
    recent_layouts = {r.get("layout") for r in mine[-(len(layouts) - 1):]} \
        if len(layouts) > 1 else set()
    layout = _least_used(layouts, [r.get("layout") for r in mine],
                         recent_layouts, date)
    n_avoid = max(len(hooks) - 2, 0)
    recent_hooks = {r.get("hook") for r in mine[-n_avoid:]} if n_avoid else set()
    hook = _least_used([str(i) for i in range(len(hooks))],
                       [r.get("hook") for r in mine], recent_hooks, date + "h")
    used_items = [r.get("item") for r in mine]
    fresh = [i for i in items if i not in used_items]
    if fresh:
        item = fresh[0]
    else:
        count = Counter(used_items)
        item = min(items, key=lambda i: (count[i], items.index(i)))
    return {"item": item, "look": look, "layout": layout, "hook": int(hook),
            "seed": _h(date, fmt, item) % 100000}


def log(path: Path, row: dict) -> None:
    new = not path.exists()
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in COLUMNS})
