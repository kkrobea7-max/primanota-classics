"""Shared plumbing for every format: piece data, notes, audio, keyboard
geometry, text, and the parallel frame encoder.

Everything here is free and local: MIDI and the SoundFont come from this
repository, sound from FluidSynth, pictures from Pillow and numpy, the file
from ffmpeg. Frames are a pure function of time, so a render is repeatable
and can be split across processes.
"""

from __future__ import annotations

import json
import math
import multiprocessing as mp
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import mido
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
PKG = Path(__file__).resolve().parent
PIECES = ROOT / "web/src/data/pieces.json"
PLAYBACK = ROOT / "web/public/playback"
SOUNDFONT = ROOT / "web/public/soundfonts/GeneralUser-GS.sf2"
FONTS = PKG / "fonts"

W, H, FPS = 1080, 1920, 30
# Keep key content out of the app overlays: top ~150 px, bottom ~350 px,
# right ~140 px.
SAFE_TOP, SAFE_BOTTOM, SAFE_RIGHT = 150, H - 350, W - 140

CREDIT = "MIDI: Bernd Krueger, piano-midi.de (CC BY-SA 3.0 DE)"


# ── data ────────────────────────────────────────────────────────────────────

def load_data() -> dict:
    return json.loads(PIECES.read_text(encoding="utf-8"))


def piece_by_id(pid: str) -> dict:
    for p in load_data()["pieces"]:
        if p["id"] == pid:
            return p
    raise SystemExit(f"unknown piece {pid}")


def short_title(p: dict) -> str:
    """The name people search for: 'Moonlight Sonata', 'Raindrop Prelude',
    'Nocturne Op.27 No.2', 'Prelude and Fugue in C major, BWV 846'."""
    t = p["title"]["en"]
    nick = re.search(r'"([^"]+)"', t)
    kinds = {"Étude": "Étude", "Prelude": "Prelude", "Polonaise": "Polonaise",
             "Variations": "Variations"}
    if nick:
        n = nick.group(1)
        first = t.split()[0]
        if t.startswith("Piano Sonata") and " " not in n:
            return f"{n} Sonata"
        if first in kinds and kinds[first].lower() not in n.lower():
            return f"{n} {kinds[first]}"
        return n
    t = t.replace("The Well-Tempered Clavier I, ", "")
    if "BWV" in t:
        return t
    t = re.sub(r",? ?WoO.*$", "", t)
    t = re.sub(r" \(.*?\)", "", t)
    t = re.sub(r" in [A-G](-sharp|-flat)? (major|minor)$", "", t)
    return t.strip(" ,")


def surname(p: dict) -> str:
    return p["composer"]["en"].split()[-1]


@dataclass
class Note:
    t: float
    dur: float
    pitch: int
    vel: int
    hand: str = ""      # "R", "L" or ""
    finger: int = 0     # 1-5, 0 = none
    tag: str = ""       # format-specific marker

    @property
    def end(self) -> float:
        return self.t + self.dur


def read_midi(path: Path) -> list[Note]:
    """Notes of a MIDI file in seconds (tempo map applied by mido)."""
    mid = mido.MidiFile(str(path))
    t, active, notes = 0.0, {}, []
    for msg in mid:
        t += msg.time
        if msg.type == "note_on" and msg.velocity > 0:
            active.setdefault(msg.note, []).append((t, msg.velocity))
        elif msg.type in ("note_off", "note_on") and active.get(msg.note):
            start, vel = active[msg.note].pop(0)
            notes.append(Note(start, max(t - start, 0.05), msg.note, vel))
    notes.sort(key=lambda n: (n.t, n.pitch))
    return notes


def window(notes: list[Note], start: float, end: float, offset: float,
           clip: bool = True, carry: bool = False) -> list[Note]:
    """Notes starting in [start, end), moved so `start` lands on `offset`.
    With carry, notes already sounding at `start` are kept from `start`."""
    out = []
    for n in notes:
        if carry and n.t < start - 1e-6 < n.end - 0.05:
            dur = (min(n.end, end) if clip else n.end) - start
            out.append(Note(offset, dur, n.pitch, n.vel, n.hand, n.finger,
                            n.tag))
        elif start - 1e-6 <= n.t < end:
            dur = min(n.dur, end - n.t) if clip else n.dur
            out.append(Note(n.t - start + offset, dur, n.pitch, n.vel,
                            n.hand, n.finger, n.tag))
    return out


def write_midi(notes: list[Note], path: Path) -> None:
    """Notes (seconds) to a type-0 MIDI at 120 bpm, 480 ticks per beat."""
    tpb, tempo = 480, 500000
    ev = []
    for n in notes:
        ev.append((n.t, 1, n.pitch, n.vel))
        ev.append((n.t + n.dur, 0, n.pitch, 0))
    ev.sort(key=lambda e: (e[0], e[1]))
    tr = mido.MidiTrack()
    tr.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
    tr.append(mido.Message("program_change", program=0, time=0))
    last = 0
    for t, on, p, v in ev:
        tick = int(round(t * tpb * 1e6 / tempo))
        tr.append(mido.Message("note_on", note=p, velocity=v if on else 0,
                               time=tick - last))
        last = tick
    mf = mido.MidiFile(ticks_per_beat=tpb)
    mf.tracks.append(tr)
    mf.save(str(path))


NOTE_NAMES_SHARP = ["C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A",
                    "A♯", "B"]
NOTE_NAMES_FLAT = ["C", "D♭", "D", "E♭", "E", "F", "G♭", "G", "A♭", "A",
                   "B♭", "B"]


def key_tonic(key: str) -> tuple[int, bool]:
    """'c#' -> (1, minor), 'Ab' -> (8, major). Lower case means minor."""
    names = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
    pc = names[key[0].lower()]
    if len(key) > 1 and key[1] == "#":
        pc += 1
    if len(key) > 1 and key[1] == "b":
        pc -= 1
    return pc % 12, key[0].islower()


# ── audio ───────────────────────────────────────────────────────────────────

def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def synth(mid: Path, wav: Path, gain: float = 0.8) -> Path:
    run(["fluidsynth", "-ni", "-g", str(gain), "-r", "44100", "-F", str(wav),
         str(SOUNDFONT), str(mid)])
    return wav


def synth_notes(notes: list[Note], wav: Path, shift: float = 0.0) -> Path:
    """Render notes to a wav whose time zero is `shift` seconds of video."""
    moved = [Note(n.t - shift, n.dur, n.pitch, n.vel) for n in notes]
    mid = wav.with_suffix(".mid")
    write_midi(moved, mid)
    return synth(mid, wav)


@dataclass
class Clip:
    """Place `wav` from `src_start` for `length` seconds at video time `at`."""
    wav: Path
    at: float
    src_start: float = 0.0
    length: float | None = None
    gain_db: float = 0.0
    fade_out: float = 0.0


def _pcm(wav: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(wav),
                          "-ac", "2", "-ar", "44100", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def mix(clips: list[Clip], total: float, work: Path, fade: float = 1.4) -> Path:
    """Place clips sample-exactly on the video clock (numpy, so no filter
    can shift them), then two-pass loudnorm to -14 LUFS with true peak
    -1.5 dBTP (AAC adds 0.1-0.2 dB, so -1 would come out at -0.9)."""
    sr = 44100
    out = np.zeros((int(round(total * sr)), 2), np.float32)
    cache: dict[Path, np.ndarray] = {}
    for c in clips:
        src = cache.setdefault(c.wav, _pcm(c.wav))
        a = int(round(c.src_start * sr))
        b = len(src) if c.length is None else min(len(src),
                                                    a + int(round(c.length * sr)))
        seg = src[a:b].copy()
        if c.fade_out and len(seg):
            n = min(int(c.fade_out * sr), len(seg))
            seg[-n:] *= np.linspace(1, 0, n, dtype=np.float32)[:, None]
        if c.gain_db:
            seg *= 10 ** (c.gain_db / 20)
        at = int(round(c.at * sr))
        n = max(0, min(len(seg), len(out) - at))
        out[at:at + n] += seg[:n]
    n = int(fade * sr)
    out[-n:] *= np.linspace(1, 0, n, dtype=np.float32)[:, None]
    raw = work / "mix.wav"
    pcm16 = (np.clip(out, -1, 1) * 32767).astype("<i2")
    import wave
    with wave.open(str(raw), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    target = "I=-14:TP=-1.5:LRA=11"
    p = subprocess.run(["ffmpeg", "-i", str(raw), "-af",
                        f"loudnorm={target}:print_format=json", "-f", "null",
                        "-"], capture_output=True, text=True)
    m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr,
                             re.S).group(0))
    final = work / "final.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af",
         f"loudnorm={target}:measured_I={m['input_i']}:"
         f"measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
         f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:"
         f"linear=true", "-ar", "44100", str(final)])
    return final


# ── keyboard geometry ───────────────────────────────────────────────────────

BLACK_PC = {1, 3, 6, 8, 10}


def is_black(p: int) -> bool:
    return p % 12 in BLACK_PC


class Keyboard:
    """Flat keyboard spanning x0..x1, extended to whole white keys and to at
    least `min_span` semitones inside A0..C8."""

    def __init__(self, lo: int, hi: int, x0: float = 60, x1: float = W - 60,
                 min_span: int = 24):
        while hi - lo < min_span:
            lo, hi = lo - 1, hi + 1
        lo, hi = max(lo, 21), min(hi, 108)
        while is_black(lo):
            lo -= 1
        while is_black(hi):
            hi += 1
        self.lo, self.hi = lo, hi
        whites = [p for p in range(lo, hi + 1) if not is_black(p)]
        self.ww = (x1 - x0) / len(whites)
        self.x: dict[int, tuple[float, float]] = {}
        for i, p in enumerate(whites):
            self.x[p] = (x0 + i * self.ww, x0 + (i + 1) * self.ww)
        bw = self.ww * 0.62
        for p in range(lo, hi + 1):
            if is_black(p):
                edge = self.x[p - 1][1]
                self.x[p] = (edge - bw / 2, edge + bw / 2)
        self.x0, self.x1 = x0, x1

    def centre(self, p: int) -> float:
        a, b = self.x[p]
        return (a + b) / 2

    @classmethod
    def for_notes(cls, notes: list[Note], pad: int = 2, **kw) -> "Keyboard":
        return cls(min(n.pitch for n in notes) - pad,
                   max(n.pitch for n in notes) + pad, **kw)


# ── text ────────────────────────────────────────────────────────────────────

_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    key = (name, int(size))
    if key not in _font_cache:
        p = FONTS / name
        _font_cache[key] = ImageFont.truetype(str(p), int(size))
    return _font_cache[key]


_cmaps: dict[str, set[int]] = {}
FALLBACKS = ("NotoMusic-400.ttf", "Inter-500.ttf")


def _has(f, ch: str) -> bool:
    if ch in " \n":
        return True
    if f.path not in _cmaps:
        from fontTools.ttLib import TTFont
        _cmaps[f.path] = set(TTFont(f.path).getBestCmap())
    return ord(ch) in _cmaps[f.path]


def runs(s: str, f) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """Split text into runs, each in the first font that has its glyphs
    (sharps and flats come from Noto Music, superscripts from Inter)."""
    out: list[list] = []
    for ch in s:
        use = f
        if not _has(f, ch):
            for name in FALLBACKS:
                alt = font(name, f.size)
                if _has(alt, ch):
                    use = alt
                    break
        if out and out[-1][1] is use:
            out[-1][0] += ch
        else:
            out.append([ch, use])
    return [(a, b) for a, b in out]


def rich_len(d: ImageDraw.ImageDraw, s: str, f) -> float:
    return sum(d.textlength(a, font=b) for a, b in runs(s, f))


def rich_text(d: ImageDraw.ImageDraw, xy, s: str, *a, **kw) -> None:
    f = kw.pop("font", a[0] if a else None)
    fill = kw.pop("fill", a[1] if len(a) > 1 else None)
    x, y = xy
    for a, b in runs(s, f):
        dy = 0
        if b is not f and "Noto" in b.path:
            # Centre music symbols on the capital height of the main font.
            c, g = f.getbbox("C"), b.getbbox(a)
            dy = (c[1] + c[3]) / 2 - (g[1] + g[3]) / 2
        d.text((x, y + dy), a, font=b, fill=fill)
        x += d.textlength(a, font=b)


def wrap(d: ImageDraw.ImageDraw, text: str, f, max_w: float) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if rich_len(d, trial, f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_font(d, text: str, name: str, size: int, max_w: float,
             max_lines: int = 3, min_size: int = 30):
    """Largest size <= `size` that wraps `text` into at most max_lines."""
    while size > min_size:
        f = font(name, size)
        if len(wrap(d, text, f, max_w)) <= max_lines:
            return f
        size -= 4
    return font(name, min_size)


def lerp(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(len(a)))


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def ease_io(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def add_glow(img: Image.Image, glow_small: Image.Image, radius: float,
             strength: float = 1.0) -> Image.Image:
    """Additive bloom: glow_small is a quarter-size RGB layer."""
    g = glow_small.filter(ImageFilter.GaussianBlur(radius / 4)).resize(
        (W, H), Image.BILINEAR)
    a = np.asarray(img, dtype=np.uint16)
    b = np.asarray(g, dtype=np.uint16)
    if strength != 1.0:
        b = (b * strength).astype(np.uint16)
    return Image.fromarray(np.minimum(a + b, 255).astype(np.uint8))


# ── encoder ─────────────────────────────────────────────────────────────────

_worker_state: dict = {}


def _init_worker(factory, args):
    _worker_state["draw"] = factory(*args)


def _draw(i: int) -> bytes:
    return _worker_state["draw"](i / FPS).tobytes()


def encode(factory, args: tuple, n_frames: int, wav: Path, out: Path,
           cover_at: float = 0.0, workers: int | None = None) -> None:
    """Render frames in parallel and pipe them to ffmpeg.

    `factory(*args)` must return draw(t) -> PIL.Image (RGB, W x H). It runs
    once in each worker so heavy set-up (backgrounds, fonts) is not pickled.
    """
    workers = workers or max(1, min(4, mp.cpu_count()))
    tmp = out / "final.tmp.mp4"
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "libx264",
         "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)],
        stdin=subprocess.PIPE)
    draw = factory(*args)
    draw(cover_at).save(out / "cover.jpg", quality=92)
    ctx = mp.get_context("fork")
    with ctx.Pool(workers, initializer=_init_worker,
                  initargs=(factory, args)) as pool:
        for buf in pool.imap(_draw, range(n_frames), chunksize=4):
            enc.stdin.write(buf)
    enc.stdin.close()
    if enc.wait() != 0:
        raise SystemExit("ffmpeg failed")
    tmp.rename(out / "final.mp4")


def tools_present() -> None:
    for tool in ("ffmpeg", "ffprobe", "fluidsynth"):
        if not shutil.which(tool):
            raise SystemExit(f"{tool} is not installed")


def workdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="reel_"))
