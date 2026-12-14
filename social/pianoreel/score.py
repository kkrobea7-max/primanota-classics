"""The opening bars from pieces.json as timed notes with hands, and
fingering from pianoplayer (the same engine bach-to-basics uses)."""

from __future__ import annotations

import contextlib
import io
import tempfile
from fractions import Fraction
from pathlib import Path

from .core import Note

DUR = {"w": 4, "h": 2, "q": 1, "8": Fraction(1, 2), "16": Fraction(1, 4),
       "32": Fraction(1, 8), "64": Fraction(1, 16)}
LETTER_PC = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}


def key_to_midi(k: str) -> tuple[int, str]:
    """'d#/5' -> (75, 'D♯')."""
    name, octv = k.split("/")
    pc = LETTER_PC[name[0]]
    acc = name[1:]
    alter = acc.count("#") - acc.count("b")
    sym = "♯" * acc.count("#") + "♭" * acc.count("b")
    return 12 * (int(octv) + 1) + pc + alter, name[0].upper() + sym


def beats(tok: dict) -> Fraction:
    d = tok["duration"].rstrip("r")
    dots = d.count("d")
    base = Fraction(DUR[d.replace("d", "")])
    val = base * (2 - Fraction(1, 2 ** dots))
    tu = tok.get("tuplet")
    if tu:
        val = val * tu["notesOccupied"] / tu["numNotes"]
    return val


def score_notes(piece: dict) -> tuple[list[dict], float]:
    """[{beat, beats, pitch, name, hand, measure}] and total beats."""
    out, total = [], Fraction(0)
    start = Fraction(0)
    for mi, m in enumerate(piece["score"]["measures"]):
        length = Fraction(0)
        for staff, hand in (("treble", "R"), ("bass", "L")):
            b = start
            for tok in m[staff]:
                d = beats(tok)
                if not tok["duration"].endswith("r"):
                    for k in tok["keys"]:
                        p, nm = key_to_midi(k)
                        out.append({"beat": b, "beats": d, "pitch": p,
                                    "name": nm, "hand": hand, "measure": mi})
                b += d
            length = max(length, b - start)
        start += length
    out.sort(key=lambda n: (n["beat"], n["pitch"]))
    return out, float(start)


def fingering(sn: list[dict], piece: dict) -> list[int]:
    """Finger numbers (1-5) for each score note, from pianoplayer.

    Built as a two-part MusicXML with music21, annotated by pianoplayer's
    Parncutt-style optimiser. Returns 0 where it gives no number."""
    import music21 as m21
    from pianoplayer.core import run_annotate
    ts = piece["score"]["timeSignature"]
    sc = m21.stream.Score()
    parts = {}
    for hand in ("R", "L"):
        part = m21.stream.Part()
        part.insert(0, m21.meter.TimeSignature(ts))
        part.insert(0, m21.clef.TrebleClef() if hand == "R"
                    else m21.clef.BassClef())
        groups: dict = {}
        for i, n in enumerate(sn):
            if n["hand"] == hand:
                groups.setdefault((n["beat"], n["beats"]), []).append(i)
        for (b, d), idx in sorted(groups.items()):
            ps = [sn[i]["pitch"] for i in idx]
            el = (m21.note.Note(ps[0]) if len(ps) == 1
                  else m21.chord.Chord(sorted(ps)))
            el.quarterLength = float(d)
            part.insert(float(b), el)
        parts[hand] = part
        sc.insert(0, part)
    sc = sc.makeNotation()
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "in.xml"
        out = Path(tmp) / "out.xml"
        sc.write("musicxml", fp=str(xml))
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            run_annotate(str(xml), outputfile=str(out), n_measures=100,
                         auto_routing=False, rpart=0, lpart=1, quiet=True)
        res = m21.converter.parse(str(out))
    found: dict[tuple, int] = {}
    for pi, part in enumerate(res.parts):
        hand = "R" if pi == 0 else "L"
        for el in part.flatten().notes:
            fs = [a.fingerNumber for a in el.articulations
                  if isinstance(a, m21.articulations.Fingering)]
            pitches = [p.midi for p in el.pitches]
            pitches = sorted(pitches)
            fs_sorted = fs if len(fs) == len(pitches) else fs[:len(pitches)]
            for p, f in zip(pitches, fs_sorted):
                found[(hand, float(el.offset), p)] = int(f)
    return [found.get((n["hand"], float(n["beat"]), n["pitch"]), 0)
            for n in sn]
