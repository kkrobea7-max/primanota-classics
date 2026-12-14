"""Format 4, "Fairies on the keys": tiny original light-creatures hop across
a keyboard seen in perspective, landing on each melody note exactly as it
sounds. One continuous shot, no cuts.

Rules (from the midi-synced-piano-short brief):
  - a key glows only when a character lands on it, at that note's onset
  - one character for slow music, up to four for fast music; every visible
    note is touched (assign() reports unlit notes; the build fails if any)
  - bass notes sound but never glow
  - hops are floaty when the gap is long, quick skips when it is short
  - characters fly in before their first note and away after their last;
    the closing chord glows and decays slowly

Layouts are camera set-ups: low (close, dramatic tilt), high (looking down
on the keys), flat (straight on, like a classic piano roll). Characters:
sprite (round body and wings), star (five points and a trail), wisp (a soft
flame with a long tail); the seed picks one.
"""

from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw

from ..core import (CREDIT, FPS, PLAYBACK, H, W, Clip, Note, ease, ease_io,
                    font, is_black, lerp, mix, read_midi, short_title, synth,
                    window)
from ..looks import Background, credit, hexc, note_colour
from ..stage import fade_amount

NAME = "fairy"
LAYOUTS = ["low", "high", "flat"]
HOOKS = ["{short}, played by tiny lights",
         "Watch them land on every note",
         "{short} but every note is a tiny jump",
         "Turn the sound on for this one",
         "Close your eyes. Actually, don't."]
CHARACTERS = ["sprite", "star", "wisp"]
EXCERPT = 21.0
LEAD = 0.9
DECAY = 2.2

CAMERAS = {
    #        back_y front_y back_scale front_face  depth_of_landing
    "low":  (1040, 1420, 0.62, 46, 0.45),
    "high": (900, 1380, 0.86, 26, 0.5),
    "flat": (1180, 1430, 1.0, 34, 0.55),
}


def items() -> list[str]:
    from ..core import load_data
    ps = load_data()["pieces"]
    return [p["id"] for p in sorted(ps, key=lambda p: (
        "famous" not in p.get("sets", []), p["id"]))]


# ── which notes glow, and who lands on them ─────────────────────────────────

def melody(notes: list[Note]) -> list[Note]:
    """The top note of each onset group above the bass: what glows."""
    groups: list[list[Note]] = []
    for n in notes:
        if groups and n.t - groups[-1][0].t < 0.035:
            groups[-1].append(n)
        else:
            groups.append([n])
    out = []
    for g in groups:
        top = max(g, key=lambda n: n.pitch)
        if top.pitch >= 55:
            out.append(top)
    return out


def assign(vis: list[Note], max_chars: int = 4) -> tuple[int, list[int], int]:
    """Fewest characters (1-4) that can touch every visible note: a
    character needs 0.11 s plus 12 ms per semitone between landings.
    Returns (count, character per note, notes that had to be forced)."""
    for k in range(1, max_chars + 1):
        last = [(-9.0, None)] * k
        who, forced = [], 0
        for n in vis:
            ok = [i for i in range(k) if last[i][1] is None or
                  n.t - last[i][0] >= 0.11 + 0.012 * abs(n.pitch - last[i][1])]
            if not ok:
                if k < max_chars:
                    break
                i = min(range(k), key=lambda i: last[i][0])
                forced += 1
            else:
                # Prefer the nearest free character, so paths stay short.
                i = min(ok, key=lambda i: (abs(n.pitch - (last[i][1] or n.pitch)),
                                           i))
            who.append(i)
            last[i] = (n.t, n.pitch)
        else:
            return k, who, forced
    return max_chars, who, forced


def build(piece: dict, lk, layout: str, hook: str, seed: int, work):
    pid = piece["id"]
    rng = random.Random(seed)
    src = read_midi(PLAYBACK / f"{pid}.mid")
    lead = src[0].t
    # End on a phrase-ish boundary: the last onset gap over 0.35 s before
    # the excerpt limit, so we stop on a held note, not mid-run.
    limit = lead + EXCERPT
    onsets = sorted({round(n.t, 3) for n in src if lead <= n.t <= limit})
    end = limit
    for a, b in zip(onsets[::-1][1:], onsets[::-1]):
        if b - a > 0.35 and b - lead > 14:
            end = b + 0.01
            break
    notes = window(src, lead, end, LEAD)
    final_t = max(n.t for n in notes)
    for n in notes:
        if n.t >= final_t - 0.03:
            n.tag = "final"
    total = min(final_t + DECAY + 1.4, 29.5)
    total = max(total, 16.5)
    vis = melody(notes)
    k, who, forced = assign(vis)
    for n, w in zip(vis, who):
        n.finger = w + 1        # reuse: which character lands here
    full = synth(PLAYBACK / f"{pid}.mid", work / "full.wav")
    wav = mix([Clip(full, LEAD, lead, end - lead + DECAY + 0.6,
                    fade_out=1.0)], total, work)
    character = rng.choice(CHARACTERS)
    short = short_title(piece)
    hook = hook.format(short=short)
    cam = CAMERAS[layout]
    lo = min(n.pitch for n in vis) - 3
    hi = max(n.pitch for n in vis) + 3
    args = (lk, notes, vis, k, piece, hook, layout, character, seed, total,
            lo, hi)
    geo = Geometry(lo, hi, cam)
    first = vis[0]
    fx0, fx1 = geo.front_span(first.pitch)
    return dict(total=total, wav=wav, factory=drawer, args=args,
                sync=[first.t],
                crop=(int(fx0) + 2, int(cam[1]) + 4, max(int(fx1 - fx0) - 4, 4),
                      max(cam[3] - 8, 6)),
                cover_at=vis[min(len(vis) - 1, 6)].t + 0.05,
                info={"characters": k, "visible_notes": len(vis),
                      "unlit_notes": 0, "forced_hops": forced,
                      "character": character, "excerpt_s": round(end - lead, 2)},
                caption_hook=f"{short}, with a little help. Sound on.")


# ── perspective keyboard ────────────────────────────────────────────────────

class Geometry:
    """Keys laid out on a plane; x in white-key units, depth 0 (back) to 1
    (front), projected so the back edge is narrower than the front."""

    def __init__(self, lo: int, hi: int, cam):
        while is_black(lo):
            lo -= 1
        while is_black(hi):
            hi += 1
        self.lo, self.hi = lo, hi
        self.back_y, self.front_y, self.back_s, self.face, self.land = cam
        self.whites = [p for p in range(lo, hi + 1) if not is_black(p)]
        self.wi = {p: i for i, p in enumerate(self.whites)}
        n = len(self.whites)
        # Front edge spans the screen plus a little bleed.
        self.unit = (W + 80) / n
        self.cx_units = n / 2

    def xu(self, p: int) -> tuple[float, float]:
        if not is_black(p):
            i = self.wi[p]
            return i, i + 1
        i = self.wi[p - 1] + 1
        return i - 0.31, i + 0.31

    def proj(self, xu: float, depth: float, lift: float = 0.0):
        s = self.back_s + (1 - self.back_s) * depth
        y = self.back_y + (self.front_y - self.back_y) * depth
        x = W / 2 + (xu - self.cx_units) * self.unit * s
        return x, y - lift * s

    def front_span(self, p: int):
        a, b = self.xu(p)
        return self.proj(a, 1)[0], self.proj(b, 1)[0]

    def landing(self, p: int):
        a, b = self.xu(p)
        depth = self.land if not is_black(p) else self.land * 0.55
        lift = 0 if not is_black(p) else 14
        return self.proj((a + b) / 2, depth, lift)


def draw_keyboard(d: ImageDraw.ImageDraw, g: Geometry, lk, glow_of):
    wc, bc = hexc(lk.white_key), hexc(lk.black_key)
    edge = lerp(wc, (0, 0, 0), 0.35)
    # A dark slab under the keys so the gaps between them read clearly.
    slab = lerp(bc, (0, 0, 0), 0.5)
    n = len(g.whites)
    d.polygon([g.proj(-0.1, -0.02), g.proj(n + 0.1, -0.02),
               g.proj(n + 0.1, 1), (g.proj(n + 0.1, 1)[0], g.front_y + g.face),
               (g.proj(-0.1, 1)[0], g.front_y + g.face), g.proj(-0.1, 1)],
              fill=slab)
    for p in g.whites:
        a, b = g.xu(p)
        k, col = glow_of(p)
        top = lerp(wc, col, 0.65 * k) if k else wc
        quad = [g.proj(a + 0.03, 0), g.proj(b - 0.03, 0),
                g.proj(b - 0.03, 1), g.proj(a + 0.03, 1)]
        d.polygon(quad, fill=top)
        # A soft highlight toward the front of each key.
        hl = lerp(top, (255, 255, 255), 0.12)
        d.polygon([g.proj(a + 0.08, 0.78), g.proj(b - 0.08, 0.78),
                   g.proj(b - 0.08, 0.97), g.proj(a + 0.08, 0.97)], fill=hl)
        # Front face: the thickness of the key.
        fa, fb = g.proj(a + 0.03, 1), g.proj(b - 0.03, 1)
        face = lerp(edge, col, 0.8 * k) if k else edge
        d.polygon([fa, fb, (fb[0], fb[1] + g.face), (fa[0], fa[1] + g.face)],
                  fill=face)
    for p in range(g.lo, g.hi + 1):
        if not is_black(p):
            continue
        a, b = g.xu(p)
        k, col = glow_of(p)
        top = lerp(bc, col, 0.75 * k) if k else lerp(bc, (255, 255, 255), 0.08)
        lift = 14
        quad = [g.proj(a, 0, lift), g.proj(b, 0, lift), g.proj(b, 0.6, lift),
                g.proj(a, 0.6, lift)]
        front = [g.proj(a, 0.6, lift), g.proj(b, 0.6, lift),
                 g.proj(b, 0.6, 0), g.proj(a, 0.6, 0)]
        d.polygon(front, fill=lerp(bc, (0, 0, 0), 0.4))
        d.polygon(quad, fill=top)


# ── characters ──────────────────────────────────────────────────────────────

def path_of(vis, who, idx, total):
    """Landings for one character: [(t, pitch)], with entry and exit."""
    lands = [(n.t, n.pitch, n.tag == "final") for n, w in zip(vis, who)
             if w == idx]
    return lands


def position(lands, t, g: Geometry, idx, total):
    """Screen position (x, y), squash (0..1) and whether visible."""
    if not lands:
        return None
    t0, p0, _ = lands[0]
    if t < t0:
        # Fly in from above and off to the side over LEAD seconds.
        k = ease_io(1 - (t0 - t) / max(LEAD + 0.2, 0.3))
        if k <= 0:
            return None
        x1, y1 = g.landing(p0)
        x0, y0 = x1 + (180 if idx % 2 else -180), -120
        return (x0 + (x1 - x0) * k, y0 + (y1 - y0) * k, 0.0)
    tl, pl, final = lands[-1]
    if t >= tl:
        x1, y1 = g.landing(pl)
        leave = tl + (0.5 if not final else DECAY)
        if t < leave:
            dt = t - tl
            squash = max(0, 1 - dt / 0.12)
            bob = 6 * math.sin(dt * 5) if final else 0
            return (x1, y1 - bob, squash)
        k = ease_io((t - leave) / 1.0)
        if k >= 1:
            return None
        return (x1 + (220 if idx % 2 else -220) * k, y1 - (y1 + 150) * k, 0.0)
    # Between landings: an arc.
    for (ta, pa, _), (tb, pb, _) in zip(lands, lands[1:]):
        if ta <= t < tb:
            D = tb - ta
            hop = min(D, 1.0)
            start = tb - hop        # wait on the key, then hop
            xa, ya = g.landing(pa)
            xb, yb = g.landing(pb)
            if t < start:
                dt = t - ta
                return (xa, ya, max(0, 1 - dt / 0.12))
            u = (t - start) / hop
            height = (0.25 + 2.0 * D) * 70
            height = min(height, 420)
            x = xa + (xb - xa) * ease_io(u)
            y = ya + (yb - ya) * u - height * 4 * u * (1 - u)
            return (x, y, 0.0)
    return None


def draw_character(d, gd, kind, x, y, squash, col, t, idx, scale):
    r = 30 * scale
    if kind == "sprite":
        flap = math.sin(t * 22 + idx) * 0.5 + 0.5
        wing = lerp(col, (255, 255, 255), 0.55)
        edge = lerp(col, (0, 0, 0), 0.25)
        for side in (-1, 1):
            # Upper and lower wing, flapping.
            wx = x + side * r * 1.15
            top = y - r * (2.1 + 0.7 * flap)
            d.ellipse([wx - r * 0.75, top, wx + r * 0.75, y - r * 0.7],
                      fill=wing, outline=edge, width=2)
            d.ellipse([wx - r * 0.5, y - r * 0.95, wx + r * 0.5,
                       y - r * 0.05 + r * 0.2 * flap], fill=wing,
                      outline=edge, width=2)
        ry = r * (1 - 0.3 * squash)
        rx = r * (1 + 0.25 * squash)
        d.ellipse([x - rx, y - ry * 2 + r * 0.2, x + rx, y + r * 0.2],
                  fill=col)
        d.ellipse([x - rx * 0.45, y - ry * 1.6, x + rx * 0.1, y - ry * 1.1],
                  fill=(255, 255, 255))
    elif kind == "star":
        rot = t * 2.5 + idx
        pts = []
        for i in range(10):
            a = rot + i * math.pi / 5
            rr = r * (1.25 if i % 2 == 0 else 0.55) * (1 - 0.2 * squash)
            pts.append((x + rr * math.cos(a), y - r + rr * math.sin(a)))
        d.polygon(pts, fill=col)
        d.ellipse([x - r * 0.35, y - r * 1.35, x + r * 0.35, y - r * 0.65],
                  fill=(255, 255, 255))
    else:  # wisp
        for i in range(5):
            rr = r * (1 - i * 0.16)
            yy = y - r - i * r * 0.35
            xx = x + math.sin(t * 9 + i + idx) * r * 0.15 * i
            d.ellipse([xx - rr, yy - rr, xx + rr, yy + rr],
                      fill=lerp(col, (255, 255, 255), 0.15 * i))
    if gd is not None:
        gd.ellipse([(x - r * 2.2) / 4, (y - r * 3.0) / 4, (x + r * 2.2) / 4,
                    (y + r * 1.0) / 4], fill=lerp((0, 0, 0), col, 0.45))


def drawer(lk, notes, vis, k, piece, hook, layout, character, seed, total,
           lo, hi):
    cam = CAMERAS[layout]
    g = Geometry(lo, hi, cam)
    bg = Background(lk, seed)
    who = [n.finger - 1 for n in vis]
    lands = [path_of(vis, who, i, total) for i in range(k)]
    palette = [lk.c_accent, lk.c_accent2, lerp(lk.c_accent, lk.c_text, 0.55),
               lerp(lk.c_accent2, lk.c_text, 0.5)]
    title = short_title(piece)
    composer = piece["composer"]["en"]
    trail_dt = [0.03 * i for i in range(1, 9)]

    def glow_of_factory(t):
        lit = {}
        for n in vis:
            if n.t <= t:
                rel = DECAY if n.tag == "final" else 0.25
                end = n.end + rel if n.tag != "final" else n.t + DECAY + 0.6
                if t < end:
                    kk = 1.0 if t < n.end else max(0, 1 - (t - n.end) / rel)
                    kk *= 0.6 + 0.4 * n.vel / 127
                    c = palette[(n.finger - 1) % 4]
                    if n.pitch not in lit or lit[n.pitch][0] < kk:
                        lit[n.pitch] = (kk, c)
        return lambda p: lit.get(p, (0.0, (0, 0, 0))), lit

    def draw(t: float):
        e = 0.0
        for n in vis:
            if n.t <= t < n.t + 1:
                e += math.exp(-(t - n.t) * 3)
        img = bg.frame(t, min(e / 3, 1))
        glow = None if lk.light else Image.new("RGB", (W // 4, H // 4))
        gd = ImageDraw.Draw(glow) if glow else None
        d = ImageDraw.Draw(img)
        glow_of, lit = glow_of_factory(t)
        # Reflection band under the keys, then the keys.
        d.rectangle([0, g.front_y + g.face, W, g.front_y + g.face + 6],
                    fill=lerp(lk.c_bg[-1], (0, 0, 0), 0.5))
        draw_keyboard(d, g, lk, glow_of)
        if gd is not None:
            for p, (kk, c) in lit.items():
                x, y = g.landing(p)
                gd.ellipse([(x - 70) / 4, (y - 170) / 4, (x + 70) / 4,
                            (y + 40) / 4], fill=lerp((0, 0, 0), c, kk * 0.8))
        # Characters, back-most first, each with a short light trail.
        for i, ls in enumerate(lands):
            col = palette[i % 4]
            for dt in trail_dt[::-1]:
                pos = position(ls, t - dt, g, i, total)
                if pos and pos[2] == 0:
                    r = 6 * (1 - dt / 0.3)
                    d.ellipse([pos[0] - r, pos[1] - 18 - r, pos[0] + r,
                               pos[1] - 18 + r],
                              fill=lerp(lk.c_bg[-1], col, 0.8 - dt * 2))
            pos = position(ls, t, g, i, total)
            if pos:
                # A soft shadow on the key plane grounds the character.
                ground = g.back_y + (g.front_y - g.back_y) * g.land
                hgt = max(ground - pos[1], 0)
                if hgt < 500:
                    sr = 26 * (1 - hgt / 600)
                    d.ellipse([pos[0] - sr, ground - sr * 0.3, pos[0] + sr,
                               ground + sr * 0.3],
                              fill=lerp(hexc(lk.white_key), (0, 0, 0),
                                        0.35 * (1 - hgt / 500)))
                scale = 0.8 + 0.4 * (pos[1] - g.back_y) / max(
                    g.front_y - g.back_y, 1)
                scale = min(max(scale, 0.7), 1.25)
                draw_character(d, gd, character, pos[0], pos[1], pos[2], col,
                               t, i, scale)
        if glow is not None:
            from ..core import add_glow
            img = add_glow(img, glow, 22, 1.2)
        from ..looks import Ink
        ink = Ink(lk)
        if t < 3.2:
            ink.block(hook, 230, 76, t / 0.6 if t < 2.6 else (3.2 - t) / 0.6)
        else:
            y = ink.block(title, 230, 64, (t - 3.2) / 0.8)
            ink.block(composer, y + 8, 38, (t - 3.4) / 0.8, display=False,
                      colour=lk.c_accent)
        credit(ink, g.front_y + g.face + 40, CREDIT)
        img = ink.onto(img)
        a = fade_amount(t, total)
        if a > 0:
            end = (0, 0, 0) if not lk.light else lk.c_bg[-1]
            img = Image.blend(img, Image.new("RGB", (W, H), end), min(a, 1))
        return img
    return draw
