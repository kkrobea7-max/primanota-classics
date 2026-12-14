"""Looks: curated visual identities that any format can wear.

A look is a whole art direction, not a colour swap: palette, a display and a
body typeface, a background with its own motion, how notes are drawn, how
the keyboard is built, and how text arrives. Each one is designed as a set so
no combination clashes; variety comes from 14 looks x per-format layouts x
text motions x hook lines, and the scheduler never repeats a look within a
week (see schedule.py).

Every look is checked by tests: text contrast at least 4.5:1 (WCAG AA)
against its own background, and every pair of looks measurably different
(see qa.look_distances).
"""

from __future__ import annotations

import colorsys
import math
import random
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .core import (rich_len, rich_text, FPS, H, W, Keyboard, Note, add_glow, ease, font, is_black,
                   lerp, wrap)

RGB = tuple[int, int, int]


def hexc(s: str) -> RGB:
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


@dataclass(frozen=True)
class Look:
    name: str
    label: str
    bg: tuple[str, ...]              # gradient stops, top to bottom
    text: str
    dim: str
    accent: str
    accent2: str
    display: str                     # font file for headlines
    body: str                        # font file for small text
    background: str                  # see Background
    notes: str                       # bars | glow | comet | outline | ink
    colour: str                      # pitch | hands | mono | velocity | primaries
    keys: str                        # classic | flat | glass | line
    text_motion: str = "rise"        # rise | pop | wipe | type
    upper: bool = False              # set headlines in capitals
    light: bool = False              # light background: no additive glow
    white_key: str = "#F5F3EE"
    black_key: str = "#16161E"
    hue_range: tuple[float, float] = (0.0, 1.0)
    plate: bool = False              # translucent plate behind headlines
    tracking: int = 0                # extra letter spacing for display text

    # Convenience colours as tuples.
    @property
    def c_text(self) -> RGB:
        return hexc(self.text)

    @property
    def c_dim(self) -> RGB:
        return hexc(self.dim)

    @property
    def c_accent(self) -> RGB:
        return hexc(self.accent)

    @property
    def c_accent2(self) -> RGB:
        return hexc(self.accent2)

    @property
    def c_bg(self) -> list[RGB]:
        return [hexc(c) for c in self.bg]

    def case(self, s: str) -> str:
        return s.upper() if self.upper else s


LOOKS: dict[str, Look] = {lk.name: lk for lk in [
    Look("velvet-gold", "Velvet & gold", ("#0E1026", "#1B1233", "#2A1236"),
         "#F5F3EE", "#B9B4CC", "#F4CD78", "#E58BA3",
         "PlayfairDisplay-700.ttf", "Inter-500.ttf", "radial", "glow",
         "pitch", "classic", "rise", hue_range=(0.02, 0.16)),
    Look("paper-ink", "Paper & ink", ("#F4EFE4", "#ECE4D3"),
         "#1C1B1F", "#5C5650", "#B23A2E", "#1F3A5F",
         "InstrumentSerif-400.ttf", "Manrope-700.ttf", "paper", "ink",
         "hands", "flat", "wipe", light=True, white_key="#FFFDF8",
         black_key="#1C1B1F"),
    Look("neon-grid", "Neon grid", ("#07060F", "#120832", "#24073F"),
         "#FFFFFF", "#B6B0D6", "#00F0FF", "#FF2E97",
         "Unbounded-600.ttf", "SpaceGrotesk-500.ttf", "grid", "comet",
         "hands", "glass", "pop", upper=True, white_key="#1A1730",
         black_key="#0B0A16", plate=True),
    Look("nocturne", "Nocturne", ("#040A18", "#0A1A38", "#13284E"),
         "#EEF3FF", "#A7B6D6", "#9CC9FF", "#FFE7A8",
         "CormorantGaramond-600.ttf", "Inter-500.ttf", "stars", "outline",
         "mono", "line", "rise", tracking=2),
    Look("emerald-salon", "Emerald salon", ("#04140F", "#0A2A20", "#0E3B2E"),
         "#F6F1E3", "#B5C9BE", "#E9C46A", "#F4A261",
         "DMSerifDisplay-400.ttf", "Manrope-500.ttf", "bokeh", "bars",
         "velocity", "classic", "rise"),
    Look("ember", "Ember", ("#120604", "#26090A", "#3A0D05"),
         "#FFF4E8", "#D9B8A6", "#FF8A3D", "#FFD166",
         "BebasNeue-400.ttf", "Inter-700.ttf", "embers", "glow",
         "pitch", "glass", "pop", upper=True, hue_range=(0.0, 0.13),
         white_key="#2A1410", black_key="#120807", tracking=3),
    Look("arctic", "Arctic", ("#EEF4FA", "#D4E3F0"),
         "#0B2239", "#3B5670", "#1F6FD8", "#0F9BC6",
         "Syne-800.ttf", "Manrope-500.ttf", "waves", "bars",
         "hands", "flat", "wipe", light=True, white_key="#FFFFFF",
         black_key="#0B2239"),
    Look("sepia", "Sepia archive", ("#1E1712", "#2E241B", "#3E3124"),
         "#F1E4CB", "#C9B59A", "#E8D3B0", "#C08552",
         "Cinzel-700.ttf", "CormorantGaramond-500i.ttf", "vignette", "ink",
         "mono", "classic", "rise", white_key="#EFE3CC",
         black_key="#1A140F", tracking=4),
    Look("lavender-haze", "Lavender haze", ("#1C1433", "#3A2452", "#5E3A6C"),
         "#FFF6FB", "#D7C6E4", "#FFC6E0", "#BFA8FF",
         "Italiana-400.ttf", "Manrope-700.ttf", "aurora", "glow",
         "pitch", "glass", "rise", hue_range=(0.72, 0.98),
         white_key="#2C2142", black_key="#150F22", tracking=2),
    Look("noir", "Noir", ("#000000", "#0B0B0B", "#141414"),
         "#FFFFFF", "#A8A8A8", "#FFFFFF", "#8C8C8C",
         "ArchivoBlack-400.ttf", "Inter-500.ttf", "spotlight", "outline",
         "mono", "classic", "type", upper=True, white_key="#ECECEC",
         black_key="#0A0A0A"),
    Look("sunset", "Sunset", ("#24103A", "#6E2852", "#A8433F"),
         "#FFF8EE", "#F2D3C4", "#FFE29A", "#FFB38A",
         "Fraunces-700.ttf", "Inter-500.ttf", "sun", "bars",
         "pitch", "flat", "pop", hue_range=(0.95, 1.12),
         white_key="#FFF4EA", black_key="#2A1023", plate=True),
    Look("bauhaus", "Bauhaus", ("#F2B93B", "#EBAA2A"),
         "#141414", "#3A2E1A", "#D62828", "#1D3557",
         "ArchivoBlack-400.ttf", "SpaceGrotesk-700.ttf", "shapes", "bars",
         "primaries", "flat", "wipe", upper=True, light=True,
         white_key="#FBF7EF", black_key="#141414"),
    Look("rose-quartz", "Rose quartz", ("#1F1418", "#33212A", "#4A2B35"),
         "#FFF3F3", "#D8BFC4", "#F7CAC9", "#92A8D1",
         "InstrumentSerif-400i.ttf", "Inter-500.ttf", "bokeh", "comet",
         "hands", "line", "rise"),
    Look("chalkboard", "Chalkboard", ("#2C4A3B", "#31523F", "#365A45"),
         "#EDEDE6", "#B9C2B8", "#F6E27F", "#9AD1F5",
         "Caveat-600.ttf", "Manrope-700.ttf", "chalk", "outline",
         "hands", "line", "type"),
]}


# ── colour of a note ────────────────────────────────────────────────────────

PRIMARIES = [hexc("#D62828"), hexc("#1D3557"), hexc("#141414")]


def note_colour(lk: Look, n: Note, light: float = 0.62) -> RGB:
    if lk.colour == "mono":
        return lk.c_accent
    if lk.colour == "hands":
        right = n.hand == "R" or (not n.hand and n.pitch >= 60)
        return lk.c_accent if right else lk.c_accent2
    if lk.colour == "velocity":
        k = min(max((n.vel - 30) / 80, 0), 1)
        return lerp(lk.c_accent2, lk.c_accent, k)
    if lk.colour == "primaries":
        return PRIMARIES[(n.pitch * 7) % 3]
    # pitch: hue walked by fifths, squeezed into the look's hue range.
    h0, h1 = lk.hue_range
    h = (h0 + (h1 - h0) * (((n.pitch * 7) % 12) / 11.0)) % 1.0
    r, g, b = colorsys.hls_to_rgb(h, light, 0.78)
    return int(r * 255), int(g * 255), int(b * 255)


# ── backgrounds ─────────────────────────────────────────────────────────────

def gradient(stops: list[RGB], w: int = W, h: int = H) -> np.ndarray:
    ys = np.linspace(0, 1, h)[:, None]
    n = len(stops) - 1
    seg = np.minimum((ys * n).astype(int), n - 1)
    k = ys * n - seg
    a = np.array(stops, dtype=np.float32)
    col = a[seg[:, 0]] * (1 - k) + a[seg[:, 0] + 1] * k
    return np.repeat(col[:, None, :], w, axis=1)


def grain(rng: np.random.Generator, amount: float, w: int = W,
          h: int = H) -> np.ndarray:
    return rng.normal(0, amount, (h, w, 1)).astype(np.float32)


class Background:
    """Static base drawn once; motion drawn at quarter size each frame."""

    def __init__(self, lk: Look, seed: int = 0):
        self.lk = lk
        self.rng = np.random.default_rng(seed)
        r = random.Random(seed)
        self.r = r
        base = gradient(lk.c_bg)
        kind = lk.background
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

        if kind in ("radial", "spotlight", "vignette", "sun"):
            cx, cy = W * 0.5, H * (0.32 if kind != "sun" else 0.62)
            d = np.sqrt((xx - cx) ** 2 + ((yy - cy) * 0.8) ** 2) / (H * 0.6)
            if kind == "radial":
                glow = np.clip(1 - d, 0, 1)[..., None] ** 2
                base += glow * np.array(lk.c_accent2, np.float32) * 0.22
            elif kind == "spotlight":
                cone = np.clip(1 - np.abs(xx - cx) / (120 + yy * 0.32), 0, 1)
                cone *= np.clip(1 - yy / (H * 0.9), 0, 1)
                base += (cone ** 1.5)[..., None] * 38
            elif kind == "sun":
                sun = np.clip(1 - np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
                              / 330, 0, 1)
                base += (np.clip(sun * 6, 0, 1) ** 2)[..., None] * \
                    (np.array(lk.c_accent, np.float32) - base) * 0.55
                halo = np.clip(1 - np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
                               / 900, 0, 1) ** 2
                base += halo[..., None] * np.array(lk.c_accent2, np.float32) * 0.18
            vig = np.clip(np.sqrt((xx - W / 2) ** 2 + (yy - H / 2) ** 2)
                          / (H * 0.62), 0, 1) ** 2
            base *= (1 - 0.55 * vig)[..., None]
            if kind == "vignette":
                base += grain(self.rng, 6)
        if kind == "paper":
            base += grain(self.rng, 5)
            fibres = self.rng.normal(0, 1, (H // 8, W // 8)).astype(np.float32)
            fib = np.asarray(Image.fromarray(
                ((fibres - fibres.min()) / np.ptp(fibres) * 255)
                .astype(np.uint8)).resize((W, H), Image.BICUBIC),
                np.float32)
            base += ((fib - 128) / 128 * 4)[..., None]
        if kind == "chalk":
            smudge = self.rng.normal(0, 1, (H // 40, W // 40)).astype(np.float32)
            sm = np.asarray(Image.fromarray(
                ((smudge - smudge.min()) / np.ptp(smudge) * 255)
                .astype(np.uint8)).resize((W, H), Image.BICUBIC), np.float32)
            base += ((sm - 128) / 128 * 7)[..., None]
            base += grain(self.rng, 7)
        if kind == "shapes":
            img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
            d = ImageDraw.Draw(img)
            red, blue, yel = PRIMARIES
            d.ellipse([W - 420, 120, W + 260, 800], fill=lerp(lk.c_bg[0], red, 0.45))
            d.rectangle([-40, 1360, 380, 1980], fill=lerp(lk.c_bg[0], blue, 0.5))
            d.polygon([(W - 60, 1500), (W + 200, 1980), (W - 420, 1980)],
                      fill=lerp(lk.c_bg[0], (241, 233, 218), 0.6))
            base = np.asarray(img, np.float32) + grain(self.rng, 3)
        self.base = np.clip(base, 0, 255).astype(np.uint8)
        self.motion = kind in ("stars", "bokeh", "embers", "aurora", "grid",
                               "waves", "radial", "spotlight")

        # Motion assets.
        q = 4
        self.qw, self.qh = W // q, H // q
        if kind in ("stars",):
            n = 220
            self.pts = [(r.uniform(0, W), r.uniform(0, H * 0.8),
                         r.uniform(0.6, 2.4), r.uniform(0, 6.28),
                         r.uniform(0.4, 1.6)) for _ in range(n)]
        if kind in ("bokeh",):
            self.pts = [(r.uniform(0, W), r.uniform(0, H), r.uniform(30, 110),
                         r.uniform(0, 6.28), r.uniform(6, 22),
                         r.choice([lk.c_accent, lk.c_accent2, lk.c_text]))
                        for _ in range(26)]
        if kind in ("embers",):
            self.pts = [(r.uniform(0, W), r.uniform(0, H), r.uniform(2, 6),
                         r.uniform(40, 140), r.uniform(0, 6.28))
                        for _ in range(90)]

    def frame(self, t: float, energy: float = 0.0) -> Image.Image:
        lk, kind = self.lk, self.lk.background
        img = Image.fromarray(self.base)
        if not self.motion:
            return img
        if kind == "radial":
            k = 0.5 + 0.5 * math.sin(t * 0.6)
            g = Image.new("RGB", (self.qw, self.qh))
            d = ImageDraw.Draw(g)
            rr = 120 + 30 * k + 60 * energy
            cx, cy = self.qw / 2, self.qh * 0.32
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                      fill=lerp((0, 0, 0), lk.c_accent, 0.10 + 0.10 * energy))
            return add_glow(img, g, 160)
        if kind == "spotlight":
            if energy <= 0.01:
                return img
            g = Image.new("RGB", (self.qw, self.qh))
            d = ImageDraw.Draw(g)
            v = int(26 * energy)
            d.ellipse([self.qw / 2 - 90, 40, self.qw / 2 + 90, 220],
                      fill=(v, v, v))
            return add_glow(img, g, 120)
        g = Image.new("RGB", (self.qw, self.qh))
        d = ImageDraw.Draw(g)
        if kind == "stars":
            for x, y, s, ph, sp in self.pts:
                tw = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * sp * 2 + ph))
                c = lerp((0, 0, 0), lk.c_text, tw * 0.9)
                xx, yy = x / 4, (y + t * 4) % (H * 0.8) / 4
                d.ellipse([xx - s / 3, yy - s / 3, xx + s / 3, yy + s / 3], fill=c)
            return add_glow(img, g, 4, 1.6)
        if kind == "bokeh":
            for x, y, rad, ph, sp, c in self.pts:
                yy = (y - t * sp) % (H + 200) - 100
                xx = x + 30 * math.sin(t * 0.3 + ph)
                rq = rad / 4
                d.ellipse([xx / 4 - rq, yy / 4 - rq, xx / 4 + rq, yy / 4 + rq],
                          fill=lerp((0, 0, 0), c, 0.10 + 0.05 * energy))
            return add_glow(img, g, 18)
        if kind == "embers":
            for x, y, s, sp, ph in self.pts:
                yy = (y - t * sp) % H
                xx = x + 24 * math.sin(t * 0.9 + ph + yy / 200)
                life = yy / H
                c = lerp((0, 0, 0), lk.c_accent, 0.35 + 0.65 * life)
                d.ellipse([xx / 4 - s / 4, yy / 4 - s / 4, xx / 4 + s / 4,
                           yy / 4 + s / 4], fill=c)
            return add_glow(img, g, 6, 1.4)
        if kind == "aurora":
            xs = np.arange(self.qw, dtype=np.float32)
            ys = np.arange(self.qh, dtype=np.float32)[:, None]
            band = np.zeros((self.qh, self.qw, 3), np.float32)
            for i, (c, f, ph) in enumerate(((lk.c_accent, 0.010, 0.0),
                                            (lk.c_accent2, 0.014, 2.0))):
                centre = self.qh * (0.18 + 0.1 * i) + 22 * np.sin(
                    xs * f + t * (0.35 + 0.1 * i) + ph)
                dist = np.abs(ys - centre) / (40 + 12 * i)
                band += np.exp(-dist ** 2)[..., None] * \
                    np.array(c, np.float32) * (0.22 + 0.1 * energy)
            g = Image.fromarray(np.clip(band, 0, 255).astype(np.uint8))
            return add_glow(img, g, 12)
        if kind == "grid":
            hz = int(self.qh * 0.36)
            c1 = lerp((0, 0, 0), lk.c_accent2, 0.5)
            for i in range(14):
                k = ((i + (t * 0.8) % 1) / 14) ** 2
                y = hz + k * (self.qh - hz)
                d.line([(0, y), (self.qw, y)], fill=lerp((0, 0, 0), c1, 0.3 + k))
            for i in range(-12, 13):
                d.line([(self.qw / 2 + i * 6, hz),
                        (self.qw / 2 + i * 70, self.qh)], fill=c1)
            d.line([(0, hz), (self.qw, hz)], fill=lerp((0, 0, 0), lk.c_accent, 0.9))
            return add_glow(img, g, 3, 0.9)
        if kind == "waves":
            # Light look: darken with thin lines instead of adding light.
            arr = np.asarray(img).copy()
            xs = np.arange(W)
            for i in range(7):
                y0 = 300 + i * 150
                ys = (y0 + 26 * np.sin(xs * 0.006 + t * 0.5 + i * 0.7)).astype(int)
                for dy in (0, 1):
                    yy = np.clip(ys + dy, 0, H - 1)
                    arr[yy, xs] = (arr[yy, xs] * 0.93).astype(np.uint8)
            return Image.fromarray(arr)
        return img


# ── notes ───────────────────────────────────────────────────────────────────

def draw_notes(img: Image.Image, glow: ImageDraw.ImageDraw | None,
               lk: Look, kb: Keyboard, notes: list[Note], t: float,
               fall_top: float, key_top: float, lookahead: float,
               show=lambda n: True, labels: bool = False,
               flow: str = "fall") -> None:
    """Notes that touch the keys exactly at their onset.

    flow="fall": notes fall onto the keys (lookahead). flow="rise": notes
    grow out of the keys at their onset and drift up (a trail of what was
    just played), so nothing is shown before it sounds."""
    d = ImageDraw.Draw(img)
    span = key_top - fall_top
    for n in notes:
        if not show(n):
            continue
        if flow == "fall":
            if n.t > t + lookahead or n.end < t:
                continue
            y_bot = key_top - (n.t - t) / lookahead * span
            y_top = key_top - (n.end - t) / lookahead * span
        else:
            if n.t > t or t - n.end > lookahead:
                continue
            y_top = key_top - (t - n.t) / lookahead * span
            y_bot = key_top - (t - min(n.end, t)) / lookahead * span
        y_top, y_bot = max(y_top, fall_top), min(y_bot, key_top)
        if y_bot - y_top < 2:
            continue
        x0, x1 = kb.x[n.pitch]
        c = note_colour(lk, n)
        style = lk.notes
        wpx = x1 - x0
        if style == "bars":
            d.rounded_rectangle([x0 + 2, y_top, x1 - 2, y_bot],
                                radius=min(10, wpx / 3, (y_bot - y_top) / 2), fill=c)
        elif style == "ink":
            d.rectangle([x0 + 3, y_top, x1 - 3, y_bot], fill=c)
            d.rectangle([x0 + 3, y_bot - 5, x1 - 3, y_bot],
                        fill=lerp(c, (0, 0, 0), 0.35))
        elif style == "glow":
            d.rounded_rectangle([x0 + 2, y_top, x1 - 2, y_bot],
                                radius=min(wpx / 2.2, (y_bot - y_top) / 2),
                                fill=lerp(c, (255, 255, 255), 0.15))
            cx = (x0 + x1) / 2
            if y_bot - y_top > 12:
                d.rounded_rectangle([cx - 2, y_top + 4, cx + 2, y_bot - 4],
                                    radius=2, fill=lerp(c, (255, 255, 255), 0.7))
            if glow is not None:
                glow.rounded_rectangle([(x0 - 4) / 4, y_top / 4, (x1 + 4) / 4,
                                        y_bot / 4], radius=3,
                                       fill=lerp((0, 0, 0), c, 0.7))
        elif style == "outline":
            d.rounded_rectangle([x0 + 3, y_top, x1 - 3, y_bot],
                                radius=min(wpx / 2.5, (y_bot - y_top) / 2),
                                outline=c, width=3,
                                fill=lerp(lk.c_bg[-1], c, 0.18))
            if glow is not None:
                glow.rounded_rectangle([x0 / 4, y_top / 4, x1 / 4, y_bot / 4],
                                       radius=3, fill=lerp((0, 0, 0), c, 0.35))
        elif style == "comet":
            cx = (x0 + x1) / 2
            steps = max(int((y_bot - y_top) / 10), 1)
            for i in range(steps):
                ya = y_top + (y_bot - y_top) * i / steps
                yb = y_top + (y_bot - y_top) * (i + 1) / steps
                k = (i + 1) / steps if flow == "fall" else 1 - i / steps
                wv = wpx * (0.18 + 0.22 * k)
                d.rectangle([cx - wv, ya, cx + wv, yb],
                            fill=lerp(lk.c_bg[-1], c, 0.25 + 0.75 * k))
            r = wpx * 0.42
            hy = y_bot if flow == "fall" else min(y_top + 2 * r, y_bot)
            d.ellipse([cx - r, hy - 2 * r, cx + r, hy],
                      fill=lerp(c, (255, 255, 255), 0.5))
            if glow is not None:
                glow.ellipse([(cx - 2 * r) / 4, (hy - 3 * r) / 4,
                              (cx + 2 * r) / 4, (hy + r) / 4], fill=c)
        if labels and n.finger and y_bot - y_top > 46:
            f = font(lk.body, int(min(wpx * 0.9, 40)))
            s = str(n.finger)
            tw = rich_len(d, s, f)
            cx = (x0 + x1) / 2
            ink = (20, 20, 24) if sum(c) > 420 else (255, 255, 255)
            rich_text(d, (cx - tw / 2, y_bot - f.size - 10), s, font=f, fill=ink)


# ── keyboard ────────────────────────────────────────────────────────────────

class KeyPainter:
    """Draws the keyboard once, then only the lit keys each frame."""

    def __init__(self, lk: Look, kb: Keyboard, top: float, bottom: float):
        self.lk, self.kb, self.top, self.bottom = lk, kb, top, bottom
        self.bh = (bottom - top) * 0.62
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        blacks = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self._draw_all(ImageDraw.Draw(layer), whites=True)
        self._draw_all(ImageDraw.Draw(blacks), whites=False)
        self.box = (0, int(top) - 8, W, int(bottom) + 8)
        self.layer = layer.crop(self.box)
        self.blacks = blacks.crop(self.box)

    def _white(self, d, p, fill=None):
        lk, x0x1 = self.lk, self.kb.x[p]
        x0, x1 = x0x1
        st = lk.keys
        wc = hexc(lk.white_key)
        if st == "classic":
            fill = fill or wc
            d.rectangle([x0 + 1, self.top, x1 - 1, self.bottom], fill=fill)
            d.rectangle([x0 + 1, self.bottom - 10, x1 - 1, self.bottom],
                        fill=lerp(fill, (0, 0, 0), 0.18))
        elif st == "flat":
            d.rounded_rectangle([x0 + 2, self.top, x1 - 2, self.bottom],
                                radius=6, fill=fill or wc)
        elif st == "glass":
            d.rounded_rectangle([x0 + 2, self.top, x1 - 2, self.bottom],
                                radius=5, fill=fill or wc,
                                outline=lerp(wc, lk.c_text, 0.25), width=1)
        elif st == "line":
            if fill:
                d.rectangle([x0 + 2, self.top, x1 - 2, self.bottom], fill=fill)
            d.line([(x0, self.top), (x0, self.bottom)],
                   fill=lerp(lk.c_bg[-1], lk.c_text, 0.35), width=1)

    def _black(self, d, p, fill=None):
        lk = self.lk
        x0, x1 = self.kb.x[p]
        bc = hexc(lk.black_key)
        st = lk.keys
        y1 = self.top + self.bh
        if st == "line":
            d.rectangle([x0, self.top, x1, y1], fill=fill or lerp(
                lk.c_bg[-1], lk.c_text, 0.16))
            return
        d.rounded_rectangle([x0, self.top - 2, x1, y1],
                            radius=4 if st != "classic" else 2, fill=fill or bc)
        if st == "classic" and not fill:
            d.rectangle([x0 + 3, y1 - 12, x1 - 3, y1 - 4],
                        fill=lerp(bc, (255, 255, 255), 0.18))

    def _draw_all(self, d, whites: bool):
        for p in range(self.kb.lo, self.kb.hi + 1):
            if is_black(p) != (not whites):
                continue
            (self._white if whites else self._black)(d, p)
        if whites and self.lk.keys == "line":
            # An opaque backing, so moving backgrounds never show through
            # the keys (it would also fool the sync check).
            d.rectangle([self.kb.x0, self.top, self.kb.x1, self.bottom],
                        fill=lerp(self.lk.c_bg[-1], (0, 0, 0), 0.25))
            for p in range(self.kb.lo, self.kb.hi + 1):
                if not is_black(p):
                    self._white(d, p)
            d.line([(self.kb.x0, self.top), (self.kb.x1, self.top)],
                   fill=self.lk.c_accent, width=2)
        if whites and self.lk.keys in ("classic", "glass"):
            d.rectangle([self.kb.x0, self.top - 4, self.kb.x1, self.top],
                        fill=self.lk.c_accent)

    def lit_fill(self, p: int, n: Note, k: float) -> RGB:
        c = note_colour(self.lk, n, 0.66)
        base = hexc(self.lk.white_key if not is_black(p) else self.lk.black_key)
        if contrast(base, c) < 1.6:
            c = self.lk.c_accent2 if contrast(base, self.lk.c_accent2) >= 1.6 \
                else lerp(c, (0, 0, 0), 0.55)
        return lerp(base, c, 0.45 + 0.5 * k)

    def draw(self, img: Image.Image, glow: ImageDraw.ImageDraw | None,
             lit: dict[int, tuple[Note, float]]) -> None:
        img.paste(self.layer, self.box[:2], self.layer)
        d = ImageDraw.Draw(img)
        for p, (n, k) in lit.items():
            if is_black(p):
                continue
            self._white(d, p, self.lit_fill(p, n, k))
            self._halo(glow, p, n, k)
        img.paste(self.blacks, self.box[:2], self.blacks)
        for p, (n, k) in lit.items():
            if not is_black(p):
                continue
            self._black(d, p, self.lit_fill(p, n, k))
            self._halo(glow, p, n, k)

    def _halo(self, glow, p, n, k):
        if glow is None:
            return
        x0, x1 = self.kb.x[p]
        c = lerp((0, 0, 0), note_colour(self.lk, n), 0.5 + 0.5 * k)
        glow.rectangle([(x0 - 6) / 4, (self.top - 40) / 4, (x1 + 6) / 4,
                        (self.top + 16) / 4], fill=c)
        if self.lk.keys == "line":
            glow.rectangle([(x0 + 2) / 4, (self.top - 260 * k) / 4,
                            (x1 - 2) / 4, self.top / 4],
                           fill=lerp((0, 0, 0), c, 0.5))


def lit_keys(notes: list[Note], t: float, release: float = 0.12,
             show=lambda n: True) -> dict[int, tuple[Note, float]]:
    """Keys sounding at t with a strength 0..1 (fades over `release` s)."""
    lit: dict[int, tuple[Note, float]] = {}
    for n in notes:
        if n.t <= t < n.end + release and show(n):
            k = 1.0 if t < n.end else 1 - (t - n.end) / release
            k *= 0.55 + 0.45 * n.vel / 127
            if n.pitch not in lit or lit[n.pitch][1] < k:
                lit[n.pitch] = (n, k)
    return lit


def energy_at(notes: list[Note], t: float) -> float:
    """0..1 'how much is happening', smoothed: drives background motion."""
    e = 0.0
    for n in notes:
        if n.t <= t < n.t + 1.2:
            e += (n.vel / 127) * math.exp(-(t - n.t) * 3)
    return min(e / 3, 1.0)


# ── text ────────────────────────────────────────────────────────────────────

class Ink:
    """Text drawn onto an RGBA layer with the look's motion."""

    def __init__(self, lk: Look):
        self.lk = lk
        self.layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.layer)

    def block(self, text: str, y: float, size: int, k: float = 1.0,
              display: bool = True, colour: RGB | None = None,
              max_w: float = W - 300, motion: str | None = None,
              align: str = "centre", x: float | None = None,
              max_lines: int = 3, line_gap: float = 1.12) -> float:
        """Draw text appearing with progress k (0..1). Returns y below."""
        lk = self.lk
        if display:
            text = lk.case(text)
        name = lk.display if display else lk.body
        f = font(name, size)
        def too_big(f):
            ls = wrap(self.d, text, f, max_w)
            return len(ls) > max_lines or max(
                rich_len(self.d, s, f) + self.lk.tracking * len(s)
                for s in ls) > max_w
        while too_big(f) and size > 30:
            size -= 4
            f = font(name, size)
        lines = wrap(self.d, text, f, max_w)
        motion = motion or lk.text_motion
        colour = colour or lk.c_text
        lh = f.size * line_gap
        if lk.plate and display and k > 0:
            widths = [rich_len(self.d, s, f) for s in lines]
            pw = max(widths) + 70
            px = (W - pw) / 2 if align == "centre" else (x or 150) - 35
            a = int(150 * ease(k))
            self.d.rounded_rectangle([px, y - 22, px + pw, y + len(lines) * lh
                                      + 10], radius=26,
                                     fill=lerp(lk.c_bg[0], (0, 0, 0), 0.3) + (a,))
        total = sum(len(s) for s in lines)
        shown = int(round(total * min(max(k, 0), 1)))
        for i, line in enumerate(lines):
            kk = ease((k * (len(lines) + 1) - i) / 1.6) if motion in (
                "rise", "pop") else ease(k)
            if kk <= 0:
                continue
            tw = rich_len(self.d, line, f)
            lx = (W - tw) / 2 if align == "centre" else (x or 150)
            ly = y + i * lh
            alpha = 255
            if motion == "rise":
                ly += 36 * (1 - kk)
                alpha = int(255 * kk)
            elif motion == "pop":
                s = 0.86 + 0.14 * kk + 0.06 * math.sin(kk * math.pi)
                fs = font(name, max(int(f.size * s), 8))
                tw2 = rich_len(self.d, line, fs)
                lx = (W - tw2) / 2 if align == "centre" else lx
                ly += (f.size - fs.size) / 2
                alpha = int(255 * min(kk * 1.6, 1))
                self._text(lx, ly, line, fs, colour, alpha)
                continue
            elif motion == "type":
                if shown <= 0:
                    break
                line = line[:shown]
                shown -= len(line)
            elif motion == "wipe":
                self._text(lx, ly, line, f, colour, 255, wipe=kk,
                           box=(lx, ly, lx + tw, ly + lh))
                continue
            self._text(lx, ly, line, f, colour, alpha)
        return y + len(lines) * lh

    def _text(self, x, y, s, f, colour, alpha, wipe=None, box=None):
        tr = self.lk.tracking if f.path.endswith(self.lk.display) else 0
        if not tr:
            if wipe is None:
                rich_text(self.d, (x, y), s, font=f, fill=colour + (alpha,))
            else:
                tmp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                rich_text(ImageDraw.Draw(tmp), (x, y), s, font=f, fill=colour + (255,))
                x1 = int(box[0] + (box[2] - box[0] + 20) * wipe)
                region = (int(box[0]) - 10, int(box[1]) - 10, x1,
                          int(box[3]) + 30)
                if region[2] > region[0]:
                    c = tmp.crop(region)
                    self.layer.alpha_composite(c, region[:2])
                    ImageDraw.Draw(self.layer).rectangle(
                        [region[0], box[3] + 6, x1, box[3] + 10],
                        fill=self.lk.c_accent + (int(255 * (1 - wipe) ** 0.5),))
            return
        # Letter-spaced: draw glyph by glyph, keeping centring.
        full = sum(rich_len(self.d, ch, f) for ch in s) + tr * (len(s) - 1)
        plain = rich_len(self.d, s, f)
        x -= (full - plain) / 2
        for ch in s:
            rich_text(self.d, (x, y), ch, font=f, fill=colour + (alpha,))
            x += rich_len(self.d, ch, f) + tr

    def width(self, text: str, size: int, display: bool = True) -> float:
        f = font(self.lk.display if display else self.lk.body, size)
        return rich_len(self.d, self.lk.case(text) if display else text, f)

    def onto(self, img: Image.Image) -> Image.Image:
        bbox = self.layer.getbbox()
        if not bbox:
            return img
        out = img.convert("RGBA")
        out.alpha_composite(self.layer.crop(bbox), bbox[:2])
        return out.convert("RGB")


def credit(ink: Ink, y: float, text: str) -> None:
    lk = ink.lk
    f = font(lk.body, 24)
    tw = rich_len(ink.d, text, f)
    rich_text(ink.d, ((W - tw) / 2, y), text, font=f,
               fill=lerp(lk.c_bg[-1], lk.c_dim, 0.85) + (255,))


def contrast(a: RGB, b: RGB) -> float:
    def lum(c):
        v = [x / 255 for x in c]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
             for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)
