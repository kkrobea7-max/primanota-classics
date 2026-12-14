"""Find the expressive chords in a piece from its notes.

A rough stand-in for expert labels: duration-weighted pitch-class profiles
in short windows, matched to chord templates, then named relative to the
piece's key. It looks for the chords theory teachers single out:
Neapolitan, augmented sixth, diminished seventh, borrowed minor iv and bVI,
deceptive cadences and Picardy thirds. Every moment in moments.json was
found this way, then checked by hand; tests re-check that the chord tones
really sound at the stated time.
"""

from __future__ import annotations

import numpy as np

from .core import Note, key_tonic

TEMPLATES = {
    "maj": (0, 4, 7), "min": (0, 3, 7), "dim": (0, 3, 6),
    "dom7": (0, 4, 7, 10), "dim7": (0, 3, 6, 9), "hdim7": (0, 3, 6, 10),
    "maj7": (0, 4, 7, 11), "min7": (0, 3, 7, 10),
}


def profile(notes: list[Note], t0: float, t1: float) -> np.ndarray:
    v = np.zeros(12)
    for n in notes:
        a, b = max(n.t, t0), min(n.end, t1)
        if b > a:
            # Bass notes count double: they define the harmony.
            v[n.pitch % 12] += (b - a) * (n.vel / 127) * (2 if n.pitch < 55 else 1)
    return v


def best_chord(v: np.ndarray) -> tuple[str, int, float]:
    if v.sum() == 0:
        return "", 0, 0.0
    u = v / np.linalg.norm(v)
    best = ("", 0, -1.0)
    for name, iv in TEMPLATES.items():
        for root in range(12):
            tpl = np.zeros(12)
            for i in iv:
                tpl[(root + i) % 12] = 1
            s = float(u @ (tpl / np.linalg.norm(tpl)))
            s -= 0.02 * (len(iv) - 3)   # prefer simpler chords on ties
            if s > best[2]:
                best = (name, root, s)
    return best


def scan(notes: list[Note], key: str, step: float = 0.25,
         span: float = 0.75) -> list[dict]:
    tonic, minor = key_tonic(key)
    end = max(n.end for n in notes)
    seq = []
    t = 0.0
    while t < end:
        name, root, s = best_chord(profile(notes, t, t + span))
        seq.append({"t": round(t, 2), "chord": name,
                    "rel": (root - tonic) % 12, "fit": round(s, 3)})
        t += step
    hits = []
    for i, c in enumerate(seq):
        rel, ch, fit = c["rel"], c["chord"], c["fit"]
        if fit < 0.86:
            continue
        tag = None
        if rel == 1 and ch == "maj":
            tag = "Neapolitan"
        elif rel == 8 and ch == "dom7":
            tag = "augmented sixth"
        elif ch == "dim7":
            tag = "diminished seventh"
        elif not minor and rel == 5 and ch == "min":
            tag = "borrowed minor iv"
        elif not minor and rel == 8 and ch == "maj":
            tag = "borrowed bVI"
        elif rel == 7 and ch in ("maj", "dom7"):
            nxt = [x for x in seq[i + 1:i + 6] if x["fit"] > 0.86
                   and (x["rel"], x["chord"]) != (7, ch)]
            if nxt and nxt[0]["rel"] in (8, 9) and nxt[0]["chord"] in ("maj", "min"):
                tag = "deceptive cadence"
        if tag and (not hits or hits[-1]["tag"] != tag
                    or c["t"] - hits[-1]["t"] > 2.0):
            hits.append({"t": c["t"], "tag": tag, "fit": fit,
                         "chord": ch, "rel": rel})
    last = [c for c in seq if c["fit"] > 0.86][-1:]
    if minor and last and last[0]["rel"] == 0 and last[0]["chord"] == "maj":
        hits.append({"t": last[0]["t"], "tag": "Picardy third",
                     "fit": last[0]["fit"], "chord": "maj", "rel": 0})
    return hits
