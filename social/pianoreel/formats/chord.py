"""Format 2, "The chord that makes it cry": one expressive chord, explained
in about 25 seconds with an ear test.

  1. the passage plays and the chord is flagged as it sounds
  2. "Without it": the same bars with that chord made plain (the moment's
     `edits` move a note or two), so the ear hears what is missing
  3. "With it": the real bars again, the chord tones named, the label and a
     two-line explanation, and the music carries on to the end

Layouts:
  keys   a big keyboard mid-screen with the chord tones named on the keys
  staff  the chord written on a grand staff above the keyboard
  wheel  the twelve notes on a circle; the chord draws its shape
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

from PIL import ImageDraw

from ..core import (rich_len, rich_text, CREDIT, PKG, PLAYBACK, H, W, Clip, Keyboard, Note, ease,
                    font, lerp, mix, piece_by_id, read_midi, short_title,
                    synth, synth_notes, window)
from ..looks import credit, note_colour
from ..stage import Stage, fade_amount

NAME = "chord"
LAYOUTS = ["keys", "staff", "wheel"]
HOOKS = ["{hook}", "Listen for the moment it changes",
         "Without this chord, it's just notes",
         "Music theory in 25 seconds: the {name}",
         "This is why {short} sounds so sad"]
MOMENTS = PKG / "data/moments.json"
GAP = 0.55
PRE, POST = 1.7, 1.6


def moments() -> list[dict]:
    return json.loads(MOMENTS.read_text(encoding="utf-8"))["moments"]


def moment(mid: str) -> dict:
    return next(m for m in moments() if m["id"] == mid)


def items() -> list[str]:
    return [m["id"] for m in moments()]


def piece_for(item: str) -> dict:
    return piece_by_id(moment(item)["piece"])


def apply_edits(notes: list[Note], m: dict) -> list[Note]:
    """The plain version: chord tones moved per m['edits'], tagged 'edit'."""
    moves = dict((a, b) for a, b in m["edits"])
    out = []
    for n in notes:
        pc = n.pitch % 12
        if m["at"] - 0.05 <= n.t < m["until"] and pc in moves:
            step = (moves[pc] - pc) % 12
            step = step if step <= 6 else step - 12
            out.append(Note(n.t, n.dur, n.pitch + step, n.vel, n.hand,
                            n.finger, "edit"))
        else:
            out.append(n)
    return out


def build(item: str, lk, layout: str, hook: str, seed: int, work):
    m = moment(item)
    piece = piece_by_id(m["piece"])
    src = read_midi(PLAYBACK / f"{m['piece']}.mid")
    full = synth(PLAYBACK / f"{m['piece']}.mid", work / "full.wav")
    hook = hook.format(hook=m["hook"], name=m["name"],
                       short=short_title(piece))

    start = max(m["start"], m["at"] - 7.0)
    a_len = m["at"] + 0.9 - start
    t_a = 0.3
    t_b = t_a + a_len + GAP
    b_len = PRE + POST
    t_c = t_b + b_len + GAP
    end = m["end"]
    total = t_c + (end - (m["at"] - PRE)) + 0.3
    if total > 29.0:
        end -= total - 29.0
        total = 29.0
    total = max(total, 16.5)

    seg_a = window(src, start, start + a_len, t_a, carry=True)
    edited = apply_edits(src, m)
    seg_b = window(edited, m["at"] - PRE, m["at"] + POST, t_b, carry=True)
    seg_c = window(src, m["at"] - PRE, end, t_c, clip=False, carry=True)
    for seg, t0, s0 in ((seg_a, t_a, start), (seg_c, t_c, m["at"] - PRE)):
        for n in seg:
            src_t = n.t - t0 + s0
            if m["at"] - 0.05 <= src_t < m["until"] and n.pitch % 12 in m["pcs"]:
                n.tag = "chord"
    for n in seg_b:
        src_t = n.t - t_b + m["at"] - PRE
        if n.tag != "edit" and m["at"] - 0.05 <= src_t < m["until"]:
            n.tag = "plain"
    notes = seg_a + seg_b + seg_c

    b_wav = synth_notes(window(edited, m["at"] - PRE, m["at"] + POST, 0,
                               carry=True),
                        work / "plain.wav")
    wav = mix([Clip(full, t_a, start, a_len, fade_out=0.35),
               Clip(b_wav, t_b, 0, b_len, fade_out=0.35),
               Clip(full, t_c, m["at"] - PRE, end - (m["at"] - PRE))],
              total, work)
    chord_times = (t_a + m["at"] - start, t_b + PRE, t_c + PRE)
    kb = Keyboard.for_notes(notes, min_span=24 if layout != "keys" else 19)
    key_top = {"keys": 1040, "staff": 1300, "wheel": 1300}[layout]
    args = (lk, kb, notes, m, hook, layout, seed, total, (t_a, t_b, t_c),
            chord_times, key_top)
    first_b = min(n.t for n in seg_b)
    first_c = min(n.t for n in seg_c)
    return dict(total=total, wav=wav, factory=drawer, args=args,
                sync=[first_b, first_c],
                crop=(int(kb.x0), key_top + 20, int(kb.x1 - kb.x0), 160),
                cover_at=chord_times[2] + 0.8,
                info={"moment": m["id"], "label": m["label"],
                      "segments": [round(x, 2) for x in (t_a, t_b, t_c)],
                      "total": round(total, 2)},
                caption_hook=f"{m['hook']}. {m['name']} ({m['label']}): "
                             "hear it with and without.",
                rights={"analysis": "chord found with social/pianoreel/"
                        "harmony.py and checked by hand; labels in DCML "
                        "roman-numeral style"})


def drawer(lk, kb, notes, m, hook, layout, seed, total, segs, chord_times,
           key_top):
    key_bottom = key_top + (260 if layout == "keys" else 240)
    fall_top = {"keys": 560, "staff": 1180, "wheel": 1240}[layout]
    flow = "fall" if layout != "wheel" else "rise"
    st = Stage(lk, kb, key_top, key_bottom, fall_top,
               lookahead=2.0 if layout == "keys" else 0.9, flow=flow,
               seed=seed)
    t_a, t_b, t_c = segs
    hot = lk.c_accent
    cool = lerp(lk.c_dim, lk.c_bg[-1], 0.2)

    def colour_of(n: Note):
        if n.tag == "chord":
            return hot
        if n.tag in ("edit", "plain"):
            return cool
        return None

    def draw(t: float):
        c = st.begin(t, notes)
        st.notes(c, notes)
        lit = st.keys(c, notes)
        # Re-colour chord tones on the keys: they are the point.
        for p, (n, k) in lit.items():
            col = colour_of(n)
            if col is None:
                continue
            x0, x1 = kb.x[p]
            d = ImageDraw.Draw(c.img)
            if n.tag == "chord":
                d.rectangle([x0 + 3, key_bottom - 34, x1 - 3, key_bottom - 8],
                            fill=col)
                if c.gd is not None:
                    c.gd.ellipse([(x0 - 20) / 4, (st.key_top - 90) / 4,
                                  (x1 + 20) / 4, (st.key_top + 30) / 4],
                                 fill=lerp((0, 0, 0), col, 0.8 * k))
        ink = c.ink
        d = ink.d
        # Section titles.
        if t < t_b - GAP / 2:
            y = ink.block(hook, 220, 78, t / 0.6)
            ink.block(f"{m_short(m)}", y + 16, 40, (t - 0.3) / 0.6,
                      display=False, colour=lk.c_accent)
            if t >= chord_times[0]:
                k = ease((t - chord_times[0]) / 0.35)
                _chip(ink, lk, "this chord", key_top - 150, k)
        elif t < t_c - GAP / 2:
            ink.block("Without it", 230, 96, (t - t_b + 0.3) / 0.5)
            ink.block(f"made plain ({m['plain_label']})", 360, 42,
                      (t - t_b) / 0.5, display=False, colour=lk.c_dim)
        else:
            k = (t - t_c + 0.3) / 0.5
            ink.block("With it", 230, 96, k)
            if t >= chord_times[2]:
                kk = (t - chord_times[2]) / 0.6
                y = ink.block(m["name"], 380, 64, kk, colour=lk.c_accent)
                f = font("Inter-500.ttf", 58)
                lbl = m["label"]
                tw = rich_len(d, lbl, f)
                if kk > 0:
                    rich_text(d, ((W - tw) / 2, y + 6), lbl, font=f,
                              fill=lk.c_text + (int(255 * min(kk, 1)),))
                if layout == "keys":
                    _names(ink, lk, kb, m, notes, chord_times[2], t, key_top)
                why_y = {"keys": 1330, "staff": 560, "wheel": 560}[layout]
                if layout == "keys":
                    why_y = key_bottom + 40
                for i, line in enumerate(m["why"]):
                    why_y = ink.block(line, why_y + (16 if i else 0), 44,
                                      (t - chord_times[2] - 1.0 - i * 1.6) / 0.8,
                                      display=False,
                                      colour=lk.c_text if i == 0 else lk.c_dim,
                                      max_w=W - 260, motion="rise")
        if layout == "staff":
            _staff(ink, lk, m, notes, t, chord_times, segs)
        if layout == "wheel":
            _wheel(ink, c, lk, m, notes, t)
        credit(ink, key_bottom + (18 if layout != "keys" else 210), CREDIT)
        return st.finish(c, fade_amount(t, total))
    return draw


def m_short(m: dict) -> str:
    p = piece_by_id(m["piece"])
    return f"{p['composer']['en']} · {short_title(p)}"


def _chip(ink, lk, text, y, k):
    if k <= 0:
        return
    d = ink.d
    f = font(lk.body, 34)
    tw = rich_len(d, text, f)
    x0 = (W - tw) / 2 - 26
    a = int(255 * k)
    d.rounded_rectangle([x0, y, x0 + tw + 52, y + 62], radius=31,
                        fill=lk.c_accent + (a,))
    rich_text(d, (x0 + 26, y + 12), text, font=f, fill=lk.c_bg[0] + (a,))
    d.polygon([(W / 2 - 14, y + 62), (W / 2 + 14, y + 62), (W / 2, y + 84)],
              fill=lk.c_accent + (a,))


def _names(ink, lk, kb, m, notes, at, t, key_top):
    """Note names floating above the chord's keys."""
    pcs = {pc: name for pc, name in zip(m["pcs"], m["names"])}
    shown = {}
    for n in notes:
        if n.tag == "chord" and at - 0.05 <= n.t <= at + 1.2:
            shown.setdefault(n.pitch % 12, n.pitch)
    d = ink.d
    f = font(lk.body, 36)
    for i, (pc, p) in enumerate(sorted(shown.items(), key=lambda x: x[1])):
        k = ease((t - at - i * 0.15) / 0.4)
        if k <= 0:
            continue
        cx = kb.centre(p)
        y = key_top - 70 - 60 * (i % 2) - 20 * (1 - k)
        s = pcs[pc]
        tw = rich_len(d, s, f)
        a = int(255 * k)
        d.rounded_rectangle([cx - tw / 2 - 16, y, cx + tw / 2 + 16, y + 52],
                            radius=14, fill=lk.c_text + (a,))
        rich_text(d, (cx - tw / 2, y + 6), s, font=f, fill=lk.c_bg[0] + (a,))


LETTERS = "CDEFGAB"


def _spell(p: int, name: str) -> tuple[int, str]:
    """Staff position (diatonic index) and accidental for pitch p spelled
    with letter name `name` (e.g. 'F♯')."""
    letter = name[0]
    acc = name[1:] if len(name) > 1 else ""
    alter = {"♯": 1, "♭": -1, "": 0}[acc]
    natural_pc = [0, 2, 4, 5, 7, 9, 11][LETTERS.index(letter)]
    octave = (p - alter - natural_pc) // 12 - 1
    return octave * 7 + LETTERS.index(letter), acc


def _staff(ink, lk, m, notes, t, chord_times, segs):
    """A grand staff; the chord sounding now is written on it."""
    d = ink.d
    gap = 26
    x0, x1 = 170, W - 170
    top_treble = 820
    top_bass = top_treble + gap * 4 + 110
    line = lerp(lk.c_bg[-1], lk.c_text, 0.7) + (255,)
    for top in (top_treble, top_bass):
        for i in range(5):
            d.line([(x0, top + i * gap), (x1, top + i * gap)], fill=line,
                   width=2)
    d.line([(x0, top_treble), (x0, top_bass + 4 * gap)], fill=line, width=3)
    fm = font("NotoMusic-400.ttf", 112)
    rich_text(d, (x0 + 12, top_treble - 52), "\U0001D11E", font=fm,
           fill=lk.c_text + (255,))
    rich_text(d, (x0 + 14, top_bass - 34), "\U0001D122",
           font=font("NotoMusic-400.ttf", 96), fill=lk.c_text + (255,))
    # Write what sounds now: chord tones in the accent colour, the plain
    # version's moved notes in the second colour, the rest dimmed.
    names = dict(zip(m["pcs"], m["names"]))
    key = piece_by_id(m["piece"])["key"]
    sharp_keys = {"G", "D", "A", "E", "B", "e", "b", "f#", "c#", "g#"}
    default = (["C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B"]
               if key in sharp_keys or "#" in key else
               ["C", "D♭", "D", "E♭", "E", "F", "G♭", "G", "A♭", "A", "B♭", "B"])
    now = {}
    for n in notes:
        if n.t <= t < n.end + 0.2 and n.dur >= 0.12:
            if n.pitch not in now or n.tag == "chord":
                now[n.pitch] = n
    if not now:
        return
    sounding = sorted(now)
    e4 = 4 * 7 + 2                      # diatonic index of E4 (treble line 1)
    g2 = 2 * 7 + 4                      # G2 (bass line 1)
    fa = font("NotoMusic-400.ttf", 70)
    cx = W / 2 + 60
    used: list[float] = []
    for p in sounding:
        n = now[p]
        spelled = names.get(p % 12) if n.tag == "chord" else default[p % 12]
        idx, acc = _spell(p, spelled or default[p % 12])
        col = (lk.c_accent if n.tag == "chord" else lk.c_accent2
               if n.tag == "edit" else lerp(lk.c_bg[-1], lk.c_text, 0.55))
        if p >= 60:
            y = top_treble + 4 * gap - (idx - e4) * gap / 2
            ledgers = [top_treble + 4 * gap + gap * k for k in range(1, 4)
                       if top_treble + 4 * gap + gap * k <= y + 1]
            ledgers += [top_treble - gap * k for k in range(1, 4)
                        if top_treble - gap * k >= y - 1]
        else:
            y = top_bass + 4 * gap - (idx - g2) * gap / 2
            ledgers = [top_bass - gap * k for k in range(1, 4)
                       if top_bass - gap * k >= y - 1]
            ledgers += [top_bass + 4 * gap + gap * k for k in range(1, 4)
                        if top_bass + 4 * gap + gap * k <= y + 1]
        x = cx + (34 if any(abs(y - u) < gap * 0.6 for u in used) else 0)
        used.append(y)
        for ly in ledgers:
            d.line([(x - 30, ly), (x + 30, ly)], fill=line, width=2)
        d.ellipse([x - 19, y - 13, x + 19, y + 13], fill=col + (255,))
        if acc:
            g = fa.getbbox(acc)
            rich_text(d, (x - 52, y - (g[1] + g[3]) / 2), acc, font=fa,
                      fill=col + (255,))


def _wheel(ink, c, lk, m, notes, t):
    """The twelve pitch classes on a circle, fifths apart so chords make
    simple shapes; the chord's notes join into a polygon."""
    d = ink.d
    cx, cy, r = W / 2, 990, 200
    names = ["C", "G", "D", "A", "E", "B", "F♯", "D♭", "A♭", "E♭", "B♭", "F"]
    order = [0, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10, 5]
    d.ellipse([cx - r, cy - r, cx + r, cy + r],
              outline=lerp(lk.c_bg[-1], lk.c_text, 0.35) + (255,), width=2)
    sounding = {}
    for n in notes:
        if n.t <= t < n.end + 0.15:
            sounding[n.pitch % 12] = n
    pts = []
    f = font(lk.body, 30)
    for i, pc in enumerate(order):
        a = -math.pi / 2 + i * math.tau / 12
        x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        on = pc in sounding
        col = lk.c_dim
        if on:
            n = sounding[pc]
            col = lk.c_accent if n.tag == "chord" else note_colour(lk, n)
            if n.tag == "chord":
                pts.append((x, y))
        rr = 22 if on else 9
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col + (255,))
        lx, ly = cx + (r + 52) * math.cos(a), cy + (r + 52) * math.sin(a)
        s = names[i]
        tw = rich_len(d, s, f)
        rich_text(d, (lx - tw / 2, ly - 18), s, font=f,
               fill=(lk.c_text if on else lk.c_dim) + (255,))
    if len(pts) >= 3:
        d.polygon(pts, fill=lk.c_accent + (70,), outline=lk.c_accent + (255,))
        if c.gd is not None:
            c.gd.polygon([(x / 4, y / 4) for x, y in pts],
                         fill=lerp((0, 0, 0), lk.c_accent, 0.5))
