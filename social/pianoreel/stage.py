"""A frame under construction: background, notes, keys, glow and text,
composed in the right order for a look."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw

from .core import H, W, Keyboard, Note, add_glow
from .looks import (Background, Ink, KeyPainter, Look, draw_notes, energy_at,
                    lit_keys)


@dataclass
class Canvas:
    img: Image.Image
    glow: Image.Image | None
    gd: ImageDraw.ImageDraw | None
    ink: Ink
    t: float


class Stage:
    def __init__(self, lk: Look, kb: Keyboard, key_top: float,
                 key_bottom: float, fall_top: float, lookahead: float = 2.2,
                 flow: str = "fall", seed: int = 0, glow_radius: float = 18):
        self.lk, self.kb = lk, kb
        self.key_top, self.key_bottom = key_top, key_bottom
        self.fall_top, self.lookahead, self.flow = fall_top, lookahead, flow
        self.bg = Background(lk, seed)
        self.kp = KeyPainter(lk, kb, key_top, key_bottom)
        self.glow_radius = glow_radius

    def begin(self, t: float, notes: list[Note] | None = None,
              energy: float | None = None) -> Canvas:
        if energy is None:
            energy = energy_at(notes, t) if notes else 0.0
        img = self.bg.frame(t, energy)
        glow = None if self.lk.light else Image.new("RGB", (W // 4, H // 4))
        return Canvas(img, glow, ImageDraw.Draw(glow) if glow else None,
                      Ink(self.lk), t)

    def notes(self, c: Canvas, notes: list[Note], show=lambda n: True,
              labels: bool = False) -> None:
        draw_notes(c.img, c.gd, self.lk, self.kb, notes, c.t, self.fall_top,
                   self.key_top, self.lookahead, show, labels, self.flow)

    def keys(self, c: Canvas, notes: list[Note], show=lambda n: True,
             release: float = 0.12, extra: dict | None = None) -> dict:
        lit = lit_keys(notes, c.t, release, show)
        if extra:
            lit.update(extra)
        self.kp.draw(c.img, c.gd, lit)
        return lit

    def finish(self, c: Canvas, fade_to_black: float = 0.0) -> Image.Image:
        img = c.img
        if c.glow is not None:
            img = add_glow(img, c.glow, self.glow_radius)
        img = c.ink.onto(img)
        if fade_to_black > 0:
            end = (0, 0, 0) if not self.lk.light else self.lk.c_bg[-1]
            img = Image.blend(img, Image.new("RGB", (W, H), end),
                              min(fade_to_black, 1.0))
        return img


def fade_amount(t: float, total: float, fade: float = 1.5) -> float:
    return max(0.0, (t - (total - fade)) / fade)
