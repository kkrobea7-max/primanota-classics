"""Format 1, "Guess the piece": the opening second plays twice, viewers
comment a guess during a countdown, then the title is revealed and the piece
plays on.

Layouts (each a different game, not a re-skin):
  countdown  a huge 3-2-1 numeral
  ring       a ring timer emptying around a question mark
  blanks     the title as letter blanks; the first letters fill in as a hint
  choice     multiple choice A/B/C, the right answer lights at the reveal
"""

from __future__ import annotations

import math
import random
import re

from PIL import ImageDraw

from ..core import (rich_len, rich_text, CREDIT, FPS, PLAYBACK, H, W, Clip, Keyboard, Note,
                    ease, font, lerp, load_data, mix, read_midi, short_title,
                    synth, window)
from ..looks import credit
from ..stage import Stage, fade_amount

NAME = "quiz"
LAYOUTS = ["countdown", "ring", "blanks", "choice"]
HOOKS = [
    "Name this piece from its first second",
    "One second. One guess.",
    "You've heard this a thousand times. Name it.",
    "Can you name it before the timer runs out?",
    "Only the opening. What is it?",
    "Pianists, this one's for you. Name it.",
    "Hint: it's {composer}. Name the piece.",
    "Comment the title before the reveal",
]
SUBHOOKS = ["Comment your guess before the reveal", "No scrolling until you guess",
            "Type it in the comments", "First note, first instinct"]

CLIP_AT = (0.4, 3.0)
COUNT_START, REVEAL = 1.6, 5.6
PIECE_SECONDS = 16.0
TOTAL = REVEAL + PIECE_SECONDS
KEY_TOP, KEY_BOTTOM = 1300, 1540


def items() -> list[str]:
    pieces = load_data()["pieces"]
    order = sorted(pieces, key=lambda p: ("famous" not in p.get("sets", []),
                                          p["id"]))
    return [p["id"] for p in order]


def decoys(piece: dict, rng: random.Random) -> list[str]:
    pieces = load_data()["pieces"]
    same = [p for p in pieces if p["composer"]["en"] == piece["composer"]["en"]
            and p["id"] != piece["id"]]
    other = [p for p in pieces if p["composer"]["en"] != piece["composer"]["en"]
             and "famous" in p.get("sets", [])]
    pick = []
    if same:
        pick.append(rng.choice(same))
    pick.append(rng.choice([p for p in other if p not in pick]))
    if len(pick) < 2:
        pick.append(rng.choice([p for p in pieces if p not in pick
                                and p["id"] != piece["id"]]))
    return [f"{short_title(p)} ({p['composer']['en'].split()[-1]})"
            for p in pick]


def answer_label(piece: dict) -> str:
    return f"{short_title(piece)} ({piece['composer']['en'].split()[-1]})"


def blanks(title: str, shown: int) -> str:
    """'Für Elise' with 1 letter per word shown -> 'F _ _   E _ _ _ _'."""
    words = []
    for w in title.split():
        cs = []
        for i, ch in enumerate(w):
            if not ch.isalpha():
                cs.append(ch)
            else:
                cs.append(ch if i < shown else "_")
        words.append(" ".join(cs))
    return "   ".join(words)


def build(piece: dict, lk, layout: str, hook: str, seed: int, work):
    pid = piece["id"]
    rng = random.Random(seed)
    title, composer = short_title(piece), piece["composer"]["en"]
    hook = hook.format(composer=composer.split()[-1])
    sub = rng.choice([s for s in SUBHOOKS if s.split()[0] not in hook])
    flow = rng.choice(["fall", "fall", "rise"])

    clip_src = read_midi(PLAYBACK / f"{pid}_1000.mid")
    full_src = read_midi(PLAYBACK / f"{pid}.mid")
    lead = full_src[0].t
    notes: list[Note] = []
    for at in CLIP_AT:
        notes += window(clip_src, 0, 1.6, at)
    body = window(full_src, lead, lead + PIECE_SECONDS, REVEAL)
    notes += body
    kb = Keyboard.for_notes(notes)

    clip_wav = synth(PLAYBACK / f"{pid}_1000.mid", work / "clip.wav")
    full_wav = synth(PLAYBACK / f"{pid}.mid", work / "full.wav")
    wav = mix([Clip(clip_wav, CLIP_AT[0], 0, 1.6),
               Clip(clip_wav, CLIP_AT[1], 0, 1.6),
               Clip(full_wav, REVEAL, lead)], TOTAL, work)

    options = None
    if layout == "choice":
        options = decoys(piece, rng) + [answer_label(piece)]
        rng.shuffle(options)

    args = (lk, kb, notes, title, composer, hook, sub, layout, flow, seed,
            options, answer_label(piece))
    return dict(total=TOTAL, wav=wav, factory=drawer, args=args,
                sync=list(CLIP_AT) + [REVEAL],
                crop=(int(kb.x0), KEY_TOP + 20, int(kb.x1 - kb.x0), 200),
                info={"notes": len(body), "keys": f"{kb.lo}-{kb.hi}",
                      "flow": flow},
                caption_hook="Can you name it from the first second? "
                             "Comment before the reveal.")


def drawer(lk, kb, notes, title, composer, hook, sub, layout, flow, seed,
           options, answer):
    fall_top = 600 if layout != "choice" else 1110
    st = Stage(lk, kb, KEY_TOP, KEY_BOTTOM, fall_top,
               lookahead=2.2 if layout != "choice" else 1.2, flow=flow,
               seed=seed)

    def show(n: Note) -> bool:
        # Falling notes only after the reveal, so the quiz stays fair.
        return n.t >= REVEAL - 0.01

    def draw(t: float):
        c = st.begin(t, notes)
        if t >= REVEAL - st.lookahead or flow == "rise":
            clean = c.img.copy() if t < REVEAL + 0.6 else None
            st.notes(c, notes, show)
            if clean is not None and layout != "choice":
                # Keep the quiz area clear until the reveal: notes appear
                # from under it, and the curtain lifts as the title lands.
                cut = int(fall_top + (1080 - fall_top) * (1 - ease(
                    (t - REVEAL + 0.1) / 0.7)))
                if cut > fall_top:
                    box = (0, fall_top - 1, W, cut)
                    c.img.paste(clean.crop(box), box[:2])
                    if c.gd is not None:
                        c.gd.rectangle([0, 0, W / 4, cut / 4], fill=(0, 0, 0))
        st.keys(c, notes)
        ink = c.ink
        d = ink.d
        if t < REVEAL:
            k_in = min(t / 0.5, 1)
            y = ink.block(hook, 230, 80, k_in)
            if layout != "choice":
                ink.block(sub, y + 22, 42, min(t / 0.8, 1), display=False,
                          colour=lk.c_accent)
            _quiz_layer(ink, lk, t, layout, title, options, answer)
        else:
            k = (t - REVEAL) / 0.6
            y = ink.block(composer, 230, 48, k, display=False,
                          colour=lk.c_accent)
            ink.block(title, y + 10, 88, (t - REVEAL - 0.15) / 0.7)
            if layout == "choice":
                _choices(ink, lk, options, answer, 1.0, t)
        credit(ink, KEY_BOTTOM + 18, CREDIT)
        return st.finish(c, fade_amount(t, TOTAL))
    return draw


def _quiz_layer(ink, lk, t, layout, title, options, answer):
    d = ink.d
    cy = 830
    if layout == "countdown":
        if t < COUNT_START:
            f = font(lk.display, 300)
            a = int(255 * (1 - 0.5 * ease(max(t - 1.2, 0) / 0.4)))
            tw = rich_len(d, "?", f)
            rich_text(d, ((W - tw) / 2, cy - 200), "?", font=f, fill=lk.c_accent + (a,))
        else:
            k = int(t - COUNT_START)
            num = str(3 - k) if k < 3 else "1"
            frac = (t - COUNT_START) % 1.0
            f = font(lk.display, int(320 * (1.0 - 0.15 * ease(frac))))
            a = int(255 * (1 - 0.6 * ease(frac)))
            tw = rich_len(d, num, f)
            rich_text(d, ((W - tw) / 2, cy - f.size * 0.62), num, font=f,
                   fill=lk.c_accent + (a,))
    elif layout == "ring":
        r = 190
        k = min(max((t - COUNT_START) / (REVEAL - COUNT_START), 0), 1)
        d.ellipse([W / 2 - r, cy - r, W / 2 + r, cy + r],
                  outline=lerp(lk.c_bg[-1], lk.c_dim, 0.5) + (255,), width=10)
        if k < 1:
            d.arc([W / 2 - r, cy - r, W / 2 + r, cy + r], -90 + 360 * k, 270,
                  fill=lk.c_accent + (255,), width=14)
        secs = max(0, math.ceil(REVEAL - max(t, COUNT_START)))
        f = font(lk.display, 200)
        s = "?" if t < COUNT_START else str(min(secs, 3) or 1)
        tw = rich_len(d, s, f)
        rich_text(d, ((W - tw) / 2, cy - f.size * 0.62), s, font=f,
               fill=lk.c_text + (255,))
    elif layout == "blanks":
        shown = 0 if t < COUNT_START + 1.4 else (1 if t < COUNT_START + 2.8
                                                  else 2)
        s = blanks(lk.case(title), shown)
        ink.block(s, cy - 60, 70, 1.0, display=True, motion="rise",
                  colour=lk.c_accent, max_w=W - 260)
        f = font(lk.body, 36)
        hint = ["", "Hint: first letters", "Hint: two letters"][shown]
        if hint:
            tw = rich_len(d, hint, f)
            rich_text(d, ((W - tw) / 2, cy + 130), hint, font=f,
                   fill=lk.c_dim + (255,))
        _bar(d, lk, t)
    elif layout == "choice":
        _choices(ink, lk, options, answer, 0.0, t)
        _bar(d, lk, t, y=1240)


def _bar(d, lk, t, y=1180):
    k = min(max((t - COUNT_START) / (REVEAL - COUNT_START), 0), 1)
    x0, x1 = 200, W - 200
    d.rounded_rectangle([x0, y, x1, y + 12], radius=6,
                        fill=lerp(lk.c_bg[-1], lk.c_dim, 0.35) + (255,))
    if k > 0:
        d.rounded_rectangle([x0, y, x0 + (x1 - x0) * (1 - k) + 1, y + 12],
                            radius=6, fill=lk.c_accent + (255,))


def _choices(ink, lk, options, title, reveal, t):
    d = ink.d
    y = 600
    for i, opt in enumerate(options):
        k = ease((t - 0.3 - i * 0.18) / 0.5)
        if k <= 0:
            continue
        right = opt == title
        hi = reveal and right
        box = [150, y, W - 170, y + 130]
        fill = (lk.c_accent if hi else lerp(lk.c_bg[0], lk.c_text, 0.08))
        a = int(255 * k * (0.35 if reveal and not right else 1))
        d.rounded_rectangle(box, radius=28, fill=fill + (a,),
                            outline=lerp(lk.c_bg[0], lk.c_text, 0.35) + (a,),
                            width=2)
        letter = "ABC"[i]
        fl = font(lk.display, 58)
        ink_c = lk.c_bg[0] if hi else lk.c_accent
        rich_text(d, (185, y + 30), letter, font=fl, fill=ink_c + (a,))
        fb = font(lk.body, 40)
        txt = opt
        while rich_len(d, txt, fb) > W - 170 - 270 and len(txt) > 4:
            txt = txt[:-2].rstrip() + "…" if not txt.endswith("…") else txt[:-2] + "…"
        rich_text(d, (265, y + 42), txt, font=fb,
               fill=(lk.c_bg[0] if hi else lk.c_text) + (a,))
        y += 160
