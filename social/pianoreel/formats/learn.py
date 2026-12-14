"""Format 3, "Learn the first bar": the opening bars from the score data,
played slowly with finger numbers, then at tempo, twice if there is time.

Fingering comes from pianoplayer (the optimiser bach-to-basics uses), so it
is a real playable suggestion, not decoration. Hands come from the staff
(treble = right, bass = left).

Layouts:
  split  the bars written out (time-proportional grand staff) with a moving
         cursor, finger numbers on the notes and the keyboard below
  hands  two hand diagrams light the finger to use, over a big keyboard
  steps  a row of note cards (name + finger) slides past like a teleprompter
"""

from __future__ import annotations

import math
import random

from PIL import ImageDraw

from ..core import (CREDIT, PLAYBACK, H, W, Clip, Keyboard, Note, ease, font,
                    lerp, load_data, mix, read_midi, rich_len, rich_text,
                    short_title, synth_notes)
from ..looks import credit, note_colour
from ..score import fingering, score_notes
from ..stage import Stage, fade_amount

NAME = "learn"
LAYOUTS = ["split", "hands", "steps"]
HOOKS = ["Learn the first bar of {short}",
         "{short}: your first bar, slowly",
         "Play this tonight: {short}",
         "The first bar of {short}, with fingers",
         "How to start {short} on piano"]
SLOW_FACTOR = 1.8
MAX_SLOW = 10.0
GAP = 0.7


def _perf_spb(piece: dict, sn: list[dict]) -> float:
    """Seconds per beat in the real performance: the time the first N onset
    groups take there, over the beats they take in the score."""
    perf = read_midi(PLAYBACK / f"{piece['id']}.mid")
    groups = []
    for n in perf:
        if not groups or n.t - groups[-1] > 0.04:
            groups.append(n.t)
    beats = sorted({float(n["beat"]) for n in sn})
    k = min(len(beats), len(groups)) - 1
    if k < 1 or beats[k] == beats[0]:
        return 0.5
    return (groups[k] - groups[0]) / (beats[k] - beats[0])


def items() -> list[str]:
    """Famous pieces first, then by how few notes the opening has."""
    out = []
    for p in load_data()["pieces"]:
        sn, _ = score_notes(p)
        out.append(("famous" not in p.get("sets", []), len(sn), p["id"]))
    return [pid for _, _, pid in sorted(out)]


def _timed(sn, fingers, spb, at, first_beat) -> list[Note]:
    out = []
    for n, f in zip(sn, fingers):
        t = at + (float(n["beat"]) - first_beat) * spb
        out.append(Note(t, max(float(n["beats"]) * spb * 0.95, 0.08),
                        n["pitch"], 84 if n["hand"] == "R" else 66,
                        n["hand"], f, n["name"]))
    return out


def _fill_fingers(sn, fingers):
    """pianoplayer leaves octaves and some chords blank: use the standard
    choice (outer fingers 5 and 1)."""
    out = list(fingers)
    groups: dict = {}
    for i, n in enumerate(sn):
        groups.setdefault((n["hand"], n["beat"]), []).append(i)
    for (hand, _), idx in groups.items():
        idx.sort(key=lambda i: sn[i]["pitch"])
        if any(out[i] == 0 for i in idx):
            if len(idx) == 1:
                out[idx[0]] = out[idx[0]] or (1 if hand == "R" else 5)
            else:
                lo, hi = idx[0], idx[-1]
                out[lo] = out[lo] or (1 if hand == "R" else 5)
                out[hi] = out[hi] or (5 if hand == "R" else 1)
                for j, i in enumerate(idx[1:-1], 1):
                    out[i] = out[i] or (j + 1 if hand == "R" else 5 - j)
    return out


def build(piece: dict, lk, layout: str, hook: str, seed: int, work):
    sn, total_beats = score_notes(piece)
    try:
        fingers = fingering(sn, piece)
        source = "pianoplayer"
    except Exception:  # pragma: no cover - keep the daily job alive
        fingers = [0] * len(sn)
        source = "default (pianoplayer failed)"
    fingers = _fill_fingers(sn, fingers)
    first_beat = float(min(n["beat"] for n in sn))
    spb = _perf_spb(piece, sn)
    span = total_beats - first_beat
    # Too long slowly? Teach bar one only.
    if span * spb * SLOW_FACTOR > MAX_SLOW and \
            any(n["measure"] == 1 for n in sn):
        keep = [i for i, n in enumerate(sn) if n["measure"] == 0]
        sn = [sn[i] for i in keep]
        fingers = [fingers[i] for i in keep]
        span = max(float(n["beat"] + n["beats"]) for n in sn) - first_beat
    slow_spb = min(spb * SLOW_FACTOR, MAX_SLOW / max(span, 0.5))
    slow_spb = max(slow_spb, spb)
    slow_len = span * slow_spb + 0.6
    fast_len = span * spb + 0.6
    t_slow = 1.0
    t_fast = t_slow + slow_len + GAP
    passes = [t_fast]
    while passes[-1] + fast_len + GAP + fast_len + 2.4 <= 28.5 and (
            len(passes) < 2 or passes[-1] + fast_len + 2.4 < 16):
        passes.append(passes[-1] + fast_len + GAP)
    total = max(passes[-1] + fast_len + 2.4, 16.5)
    total = min(total, 29.5)

    notes = _timed(sn, fingers, slow_spb, t_slow, first_beat)
    for i, tp in enumerate(passes):
        part = _timed(sn, fingers, spb, tp, first_beat)
        for n in part:
            n.tag = "fast" + str(i) + "|" + n.tag
        notes += part
    for n in notes[:len(sn)]:
        n.tag = "slow|" + n.tag
    wav = synth_notes([Note(n.t, n.dur, n.pitch, n.vel) for n in notes],
                      work / "learn.wav", shift=0.0)
    wav = mix([Clip(wav, 0.0, 0.0)], total, work)
    kb = Keyboard.for_notes(notes, pad=3, min_span=22)
    short = short_title(piece)
    hook = hook.format(short=short)
    key_top = {"split": 1300, "hands": 1080, "steps": 1300}[layout]
    args = (lk, kb, notes, sn, piece, hook, layout, seed, total,
            (t_slow, passes, slow_len, fast_len), key_top)
    return dict(total=total, wav=wav, factory=drawer, args=args,
                sync=[t_slow + 0.0] + passes,
                crop=(int(kb.x0), key_top + 20, int(kb.x1 - kb.x0),
                      140 if layout != "hands" else 200),
                cover_at=t_slow + 0.4,
                info={"notes": len(sn), "fingering": source,
                      "tempo_spb": round(spb, 3), "slow_spb": round(slow_spb, 3),
                      "passes": 1 + len(passes)},
                caption_hook=f"Learn the first bar of {short}. Fingering "
                             "suggested by pianoplayer; save it for practice.",
                rights={"fingering": "pianoplayer (MIT), automatic "
                                     "suggestion"})


def drawer(lk, kb, notes, sn, piece, hook, layout, seed, total, timing,
           key_top):
    t_slow, passes, slow_len, fast_len = timing
    key_bottom = key_top + (300 if layout == "hands" else 240)
    fall_top = {"split": 980, "hands": 1050, "steps": 1000}[layout]
    st = Stage(lk, kb, key_top, key_bottom, fall_top,
               lookahead=0.6 if layout == "hands" else 1.1, seed=seed)

    def phase(t):
        if t < t_slow + slow_len:
            return "slow", t_slow
        for tp in reversed(passes):
            if t >= tp - GAP / 2:
                return "fast", tp
        return "slow", t_slow

    def draw(t: float):
        c = st.begin(t, notes)
        st.notes(c, notes, labels=True)
        lit = st.keys(c, notes)
        ink, d = c.ink, c.ink.d
        name, t0 = phase(t)
        # Finger numbers on the pressed keys.
        f = font(lk.body, 34)
        for p, (n, k) in lit.items():
            if n.finger:
                x = kb.centre(p)
                y = key_bottom - 52
                r = 22
                col = note_colour(lk, n)
                d.ellipse([x - r, y - r, x + r, y + r], fill=col + (255,))
                s = str(n.finger)
                tw = rich_len(d, s, f)
                ink_c = (20, 20, 24) if sum(col) > 420 else (255, 255, 255)
                rich_text(d, (x - tw / 2, y - 21), s, font=f,
                          fill=ink_c + (255,))
        y = ink.block(hook, 200, 74, t / 0.5)
        label = "Slowly, with fingers" if name == "slow" else (
            "Now at tempo" if t0 == passes[0] else "Once more")
        ink.block(label, y + 18, 44, (t - t0 + 0.4) / 0.5, display=False,
                  colour=lk.c_accent)
        if layout == "split":
            _staff(ink, lk, sn, notes, t, t0, name, slow_len, fast_len)
        elif layout == "hands":
            _hands(ink, c, lk, lit)
        else:
            prefix = "slow" if name == "slow" else f"fast{passes.index(t0)}"
            _steps(ink, lk, [n for n in notes if n.tag.startswith(prefix)], t)
        if t > total - 2.4:
            ink.block("Save this and try it tonight", 930
                      if layout != "hands" else key_bottom + 40, 46,
                      (t - total + 2.4) / 0.5, display=False,
                      colour=lk.c_text)
        credit(ink, key_bottom + 18 if layout != "hands" else 1540, CREDIT)
        return st.finish(c, fade_amount(t, total))
    return draw


LETTERS = "CDEFGAB"


def _diatonic(p: int, name: str) -> int:
    letter = name[0]
    alter = name.count("♯") - name.count("♭")
    natural = [0, 2, 4, 5, 7, 9, 11][LETTERS.index(letter)]
    octave = (p - alter - natural) // 12 - 1
    return octave * 7 + LETTERS.index(letter)


def _staff(ink, lk, sn, notes, t, t0, phase, slow_len, fast_len):
    """Time-proportional grand staff: every note where it falls in time,
    its finger above it, and a cursor that moves with the playing."""
    d = ink.d
    gap = 22
    x0, x1 = 150, W - 170
    tt = 560
    tb = tt + gap * 4 + 90
    line = lerp(lk.c_bg[-1], lk.c_text, 0.6) + (255,)
    for top in (tt, tb):
        for i in range(5):
            d.line([(x0, top + i * gap), (x1, top + i * gap)], fill=line,
                   width=2)
    d.line([(x0, tt), (x0, tb + 4 * gap)], fill=line, width=3)
    rich_text(d, (x0 + 8, tt - 44), "\U0001D11E",
              font=font("NotoMusic-400.ttf", 96), fill=lk.c_text + (255,))
    rich_text(d, (x0 + 10, tb - 30), "\U0001D122",
              font=font("NotoMusic-400.ttf", 82), fill=lk.c_text + (255,))
    first = float(min(n["beat"] for n in sn))
    span = max(float(n["beat"] + n["beats"]) for n in sn) - first
    nx0, nx1 = x0 + 110, x1 - 30
    def bx(b):
        return nx0 + (b - first) / span * (nx1 - nx0)
    # Bar lines.
    for mi in sorted({n["measure"] for n in sn})[1:]:
        b = float(min(n["beat"] for n in sn if n["measure"] == mi))
        d.line([(bx(b) - 14, tt), (bx(b) - 14, tb + 4 * gap)], fill=line,
               width=2)
    # Cursor.
    plen = (slow_len if phase == "slow" else fast_len) - 0.6
    k = min(max((t - t0) / plen, 0), 1) if plen > 0 else 0
    cx = nx0 + k * (nx1 - nx0)
    d.rounded_rectangle([cx - 3, tt - 30, cx + 3, tb + 4 * gap + 30],
                        radius=3, fill=lk.c_accent + (200,))
    fa = font("NotoMusic-400.ttf", 52)
    ff = font(lk.body, 28)
    e4, g2 = 4 * 7 + 2, 2 * 7 + 4
    sounding = {n.pitch for n in notes if n.t <= t < n.end}
    for n, nn in zip(sn, notes):
        x = bx(float(n["beat"]))
        idx = _diatonic(n["pitch"], n["name"])
        if n["hand"] == "R":
            y = tt + 4 * gap - (idx - e4) * gap / 2
            led = [tt + 4 * gap + gap * j for j in range(1, 6)
                   if tt + 4 * gap + gap * j <= y + 1] + \
                  [tt - gap * j for j in range(1, 6) if tt - gap * j >= y - 1]
        else:
            y = tb + 4 * gap - (idx - g2) * gap / 2
            led = [tb - gap * j for j in range(1, 6) if tb - gap * j >= y - 1] \
                + [tb + 4 * gap + gap * j for j in range(1, 6)
                   if tb + 4 * gap + gap * j <= y + 1]
        for ly in led:
            d.line([(x - 22, ly), (x + 22, ly)], fill=line, width=2)
        passed = x <= cx + 2
        col = note_colour(lk, nn) if passed else lerp(lk.c_bg[-1],
                                                     lk.c_text, 0.8)
        r = 15 if n["pitch"] in sounding and abs(x - cx) < 40 else 12
        d.ellipse([x - r * 1.3, y - r, x + r * 1.3, y + r], fill=col + (255,))
        acc = n["name"][1:]
        if acc:
            g = fa.getbbox(acc)
            rich_text(d, (x - 44, y - (g[1] + g[3]) / 2), acc, font=fa,
                      fill=col + (255,))
        if nn.finger:
            s = str(nn.finger)
            tw = rich_len(d, s, ff)
            fy = (tt - 70) if n["hand"] == "R" else (tb + 4 * gap + 40)
            fy = min(fy, y - 50) if n["hand"] == "R" else max(fy, y + 22)
            rich_text(d, (x - tw / 2, fy), s, font=ff, fill=col + (255,))


def _hands(ink, c, lk, lit):
    """Two simple hand diagrams; the finger in use lights up."""
    d = ink.d
    active = {(n.hand or ("R" if n.pitch >= 60 else "L"), n.finger): k
              for p, (n, k) in lit.items() if n.finger}
    for hand, cx in (("L", W * 0.3), ("R", W * 0.7 - 30)):
        base_y = 890
        col_hand = lerp(lk.c_bg[-1], lk.c_text, 0.18)
        d.rounded_rectangle([cx - 95, base_y - 70, cx + 95, base_y + 70],
                            radius=46, fill=col_hand + (255,))
        # Fingers 1 (thumb) to 5; the thumb is on the inside of each hand.
        lengths = [95, 150, 170, 155, 120]
        for i in range(5):
            finger = i + 1
            side = 1 if hand == "R" else -1
            fx = cx - side * 105 + side * i * 50 if i else cx - side * 130
            top = base_y - 70 - lengths[i] if i else base_y - 60
            on = active.get((hand, finger), 0)
            col = (note_colour(lk, Note(0, 0, 72 if hand == "R" else 48, 90,
                                        hand)) if on else col_hand)
            if i == 0:
                d.rounded_rectangle([fx - 24, top, fx + 24, top + 110],
                                    radius=24, fill=col + (255,))
                ty = top + 36
            else:
                d.rounded_rectangle([fx - 22, top, fx + 22, base_y - 40],
                                    radius=22, fill=col + (255,))
                ty = top + 14
            f = font(lk.body, 30)
            s = str(finger)
            tw = rich_len(d, s, f)
            ink_c = lk.c_bg[0] if on else lk.c_dim
            rich_text(d, (fx - tw / 2, ty), s, font=f, fill=ink_c + (255,))
            if on and c.gd is not None:
                c.gd.ellipse([(fx - 40) / 4, (top - 20) / 4, (fx + 40) / 4,
                              (top + 60) / 4], fill=lerp((0, 0, 0), col, 0.6))
        f = font(lk.body, 32)
        s = "Left hand" if hand == "L" else "Right hand"
        tw = rich_len(d, s, f)
        rich_text(d, (cx - tw / 2, base_y + 84), s, font=f,
                  fill=lk.c_dim + (255,))


def _steps(ink, lk, notes, t):
    """Note cards in playing order; the current one sits in the middle."""
    d = ink.d
    groups: list[list[Note]] = []
    for n in sorted(notes, key=lambda n: (n.t, -n.pitch)):
        if groups and abs(groups[-1][0].t - n.t) < 0.02:
            groups[-1].append(n)
        else:
            groups.append([n])
    # Position: fractional index of the group at time t.
    ts = [g[0].t for g in groups]
    i = 0
    while i + 1 < len(ts) and ts[i + 1] <= t:
        i += 1
    frac = 0.0
    if i + 1 < len(ts) and t >= ts[0]:
        frac = ease(min((t - ts[i]) / max(min(ts[i + 1] - ts[i], 0.35), 0.01),
                        1.0)) if t >= ts[i] else 0.0
        frac = 0.0 if t - ts[i] < max(ts[i + 1] - ts[i] - 0.18, 0) else \
            ease((t - ts[i] - max(ts[i + 1] - ts[i] - 0.18, 0)) / 0.18)
    pos = i + frac if t >= ts[0] else -1 + ease((t - ts[0] + 0.6) / 0.6)
    cw, cy = 190, 820
    fb = font(lk.display, 64)
    ff = font(lk.body, 34)
    for j, g in enumerate(groups):
        x = W / 2 + (j - pos) * (cw + 24)
        if x < -cw or x > W + cw:
            continue
        cur = abs(j - pos) < 0.5
        s = 1.0 if cur else 0.78
        w, h = cw * s, 230 * s
        col = note_colour(lk, g[0])
        fill = col if cur else lerp(lk.c_bg[0], lk.c_text, 0.1)
        dist = min(abs(j - pos) / 3, 1)
        a = int(255 * (1 - 0.7 * dist))
        d.rounded_rectangle([x - w / 2, cy - h / 2, x + w / 2, cy + h / 2],
                            radius=28, fill=fill + (a,))
        top = g[0]
        name = top.tag.split("|")[-1]
        ink_c = (lk.c_bg[0] if cur else lk.c_text)
        f2 = fb if cur else font(lk.display, 50)
        tw = rich_len(d, name, f2)
        rich_text(d, (x - tw / 2, cy - h / 2 + 30 * s), name, font=f2,
                  fill=ink_c + (a,))
        fs = " ".join(f"{('R' if n.hand == 'R' else 'L')}{n.finger}"
                      for n in g if n.finger)
        tw = rich_len(d, fs, ff)
        rich_text(d, (x - tw / 2, cy + h / 2 - 66 * s), fs, font=ff,
                  fill=ink_c + (a,))
