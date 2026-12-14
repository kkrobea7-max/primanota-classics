#!/usr/bin/env python3
"""Render a vertical "Guess the piece from the first note" short.

Everything comes from this repository: the opening-note data in
web/src/data/pieces.json, the derivative MIDI in web/public/playback/ and the
bundled GeneralUser GS SoundFont. Nothing is downloaded and nothing costs
money, so it runs the same on a laptop and in a free GitHub Actions job.

Timeline (seconds):
  0.0        hook text on screen, keyboard visible (strong first frame)
  0.4, 3.0   the opening second plays, keys light up
  1.6 - 5.6  countdown 3, 2, 1 with "comment your guess"
  5.6        reveal: title and composer, then the piece itself with falling
             notes until the end, with a fade-out

Output folder (default social/out/<date>_<id>/):
  final.mp4  1080x1920, 30 fps, H.264 yuv420p, AAC 192k, -14 LUFS
  cover.jpg  first frame
  caption.txt, rights.json, report.txt (QA results; exit code 1 on fail)

Usage:
  python3 social/make_quiz_short.py --piece beethoven_fur_elise
  python3 social/make_quiz_short.py --auto   # next piece not yet in posts.csv
"""

from __future__ import annotations

import argparse
import colorsys
import csv
import datetime as dt
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import mido
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
PIECES = ROOT / "web/src/data/pieces.json"
PLAYBACK = ROOT / "web/public/playback"
SOUNDFONT = ROOT / "web/public/soundfonts/GeneralUser-GS.sf2"
POSTS_CSV = ROOT / "social/posts.csv"

W, H, FPS = 1080, 1920, 30
CLIP_AT = (0.4, 3.0)          # when the opening second plays
COUNT_START, REVEAL = 1.6, 5.6
PIECE_SECONDS = 16.0          # how much of the piece plays after the reveal
FADE = 1.5
TOTAL = REVEAL + PIECE_SECONDS

# Layout, kept clear of the app overlays: top ~150 px, bottom ~350 px,
# right ~140 px.
KEY_TOP, KEY_BOTTOM = 1300, 1540
FALL_TOP = 560                # notes appear here and fall to KEY_TOP
LOOKAHEAD = 2.2               # seconds a note takes to fall
MARGIN_X = 60

BG_TOP, BG_BOTTOM = (14, 16, 38), (40, 18, 54)
GOLD = (244, 205, 120)
WHITE = (245, 243, 238)
DIM = (170, 168, 190)

FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu",
             "/Library/Fonts", "/System/Library/Fonts/Supplemental"]


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for d in FONT_DIRS:
        p = Path(d) / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size)


F_HOOK = font("DejaVuSerif-Bold.ttf", 76)
F_SUB = font("DejaVuSans.ttf", 44)
F_COUNT = font("DejaVuSerif-Bold.ttf", 300)
F_TITLE = font("DejaVuSerif-Bold.ttf", 64)
F_COMPOSER = font("DejaVuSans.ttf", 50)
F_SMALL = font("DejaVuSans.ttf", 26)


# ── data ────────────────────────────────────────────────────────────────────

def load_pieces() -> dict:
    data = json.loads(PIECES.read_text(encoding="utf-8"))
    return data


def read_notes(path: Path, offset: float, trim_lead: bool = False,
               limit: float | None = None) -> list[dict]:
    """Notes of a MIDI file as [{t, dur, pitch, vel}] on the video clock."""
    mid = mido.MidiFile(str(path))
    t, active, notes = 0.0, {}, []
    for msg in mid:  # iterating a MidiFile yields delta times in seconds
        t += msg.time
        if msg.type == "note_on" and msg.velocity > 0:
            active.setdefault(msg.note, []).append((t, msg.velocity))
        elif msg.type in ("note_off", "note_on"):
            if active.get(msg.note):
                start, vel = active[msg.note].pop(0)
                notes.append({"t": start, "dur": max(t - start, 0.05),
                              "pitch": msg.note, "vel": vel})
    notes.sort(key=lambda n: n["t"])
    lead = notes[0]["t"] if (trim_lead and notes) else 0.0
    out = []
    for n in notes:
        s = n["t"] - lead
        if limit is not None and s >= limit:
            continue
        out.append({**n, "t": s + offset})
    return out, lead


def piece_title(p: dict) -> tuple[str, str]:
    return p["title"]["en"], p["composer"]["en"]


# ── audio ───────────────────────────────────────────────────────────────────

def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def synth(mid: Path, wav: Path) -> None:
    run(["fluidsynth", "-ni", "-g", "0.8", "-r", "44100", "-F", str(wav),
         str(SOUNDFONT), str(mid)])


def normalise_loudness(src: Path, dst: Path) -> None:
    """Two-pass loudness normalisation to -14 LUFS, true peak -1.5 dBTP."""
    target = "I=-14:TP=-1.5:LRA=11"
    p = subprocess.run(["ffmpeg", "-i", str(src), "-af",
                        f"loudnorm={target}:print_format=json", "-f", "null",
                        "-"], capture_output=True, text=True)
    m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr,
                             re.S).group(0))
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-af",
         f"loudnorm={target}:measured_I={m['input_i']}:"
         f"measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
         f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:"
         f"linear=true", "-ar", "44100", str(dst)])


def build_audio(pid: str, lead: float, work: Path) -> Path:
    clip_wav, full_wav = work / "clip.wav", work / "full.wav"
    synth(PLAYBACK / f"{pid}_1000.mid", clip_wav)
    synth(PLAYBACK / f"{pid}.mid", full_wav)
    mix = work / "mix.wav"
    d1, d2 = int(CLIP_AT[0] * 1000), int(CLIP_AT[1] * 1000)
    d3 = int(REVEAL * 1000)
    fade_start = TOTAL - FADE
    fc = (
        f"[0:a]atrim=0:1.6,adelay={d1}|{d1}[a];"
        f"[0:a]atrim=0:1.6,adelay={d2}|{d2}[b];"
        f"[1:a]atrim=start={lead:.4f},asetpts=PTS-STARTPTS,"
        f"adelay={d3}|{d3}[c];"
        f"[a][b][c]amix=inputs=3:normalize=0,"
        f"apad,atrim=0:{TOTAL:.3f},afade=t=out:st={fade_start:.3f}:d={FADE}[m]"
    )
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(clip_wav),
         "-i", str(full_wav), "-filter_complex", fc, "-map", "[m]",
         "-ar", "44100", "-ac", "2", str(mix)])
    final = work / "final.wav"
    normalise_loudness(mix, final)
    return final


# ── keyboard geometry ───────────────────────────────────────────────────────

BLACK_PC = {1, 3, 6, 8, 10}


def is_black(p: int) -> bool:
    return p % 12 in BLACK_PC


class Keyboard:
    def __init__(self, lo: int, hi: int):
        # Extend to white keys and to at least two octaves, inside A0..C8.
        while hi - lo < 24:
            lo, hi = lo - 1, hi + 1
        lo, hi = max(lo, 21), min(hi, 108)
        while is_black(lo):
            lo -= 1
        while is_black(hi):
            hi += 1
        self.lo, self.hi = lo, hi
        whites = [p for p in range(lo, hi + 1) if not is_black(p)]
        self.ww = (W - 2 * MARGIN_X) / len(whites)
        self.x: dict[int, tuple[float, float]] = {}
        for i, p in enumerate(whites):
            x0 = MARGIN_X + i * self.ww
            self.x[p] = (x0, x0 + self.ww)
        bw = self.ww * 0.62
        for p in range(lo, hi + 1):
            if is_black(p):
                edge = self.x[p - 1][1]
                self.x[p] = (edge - bw / 2, edge + bw / 2)


def pitch_colour(p: int, light: float = 0.62) -> tuple[int, int, int]:
    # Each pitch class its own hue, walked by fifths so neighbours differ.
    h = ((p * 7) % 12) / 12.0
    r, g, b = colorsys.hls_to_rgb(h, light, 0.75)
    return int(r * 255), int(g * 255), int(b * 255)


# ── frame drawing ───────────────────────────────────────────────────────────

def background() -> Image.Image:
    bg = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(bg)
    for y in range(H):
        k = y / (H - 1)
        d.line([(0, y), (W, y)], fill=tuple(
            int(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * k) for i in range(3)))
    return bg


def centred(d: ImageDraw.ImageDraw, y: float, text: str, f, fill,
            max_w: int = W - 2 * 150) -> float:
    """Draw wrapped, centred text; returns the y below it."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if d.textlength(trial, font=f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lh = f.size * 1.18
    for i, line in enumerate(lines):
        tw = d.textlength(line, font=f)
        d.text(((W - tw) / 2, y + i * lh), line, font=f, fill=fill)
    return y + len(lines) * lh


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def draw_frame(t: float, bg: Image.Image, kb: Keyboard, notes: list[dict],
               title: str, composer: str) -> Image.Image:
    img = bg.copy()
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    d, g = ImageDraw.Draw(img), ImageDraw.Draw(glow)

    # Which keys sound now.
    lit: dict[int, float] = {}
    for n in notes:
        if n["t"] <= t < n["t"] + n["dur"]:
            lit[n["pitch"]] = max(lit.get(n["pitch"], 0), n["vel"] / 127)

    # Falling notes (after the reveal only, so the quiz stays fair).
    if t >= REVEAL - LOOKAHEAD:
        span = KEY_TOP - FALL_TOP
        for n in notes:
            if n["t"] < REVEAL - 0.01:
                continue
            if n["t"] > t + LOOKAHEAD or n["t"] + n["dur"] < t:
                continue
            y_bot = KEY_TOP - (n["t"] - t) / LOOKAHEAD * span
            y_top = KEY_TOP - (n["t"] + n["dur"] - t) / LOOKAHEAD * span
            y_top, y_bot = max(y_top, FALL_TOP), min(y_bot, KEY_TOP)
            if y_bot - y_top < 2:
                continue
            x0, x1 = kb.x[n["pitch"]]
            c = pitch_colour(n["pitch"])
            d.rounded_rectangle([x0 + 2, y_top, x1 - 2, y_bot], radius=8,
                                fill=c)
            g.rounded_rectangle([x0 - 4, y_top, x1 + 4, y_bot], radius=12,
                                fill=tuple(int(v * 0.55) for v in c))
        # Fade the top edge so notes appear rather than pop.
        for i in range(40):
            a = 1 - i / 40
            y = FALL_TOP + i
            d.line([(0, y), (W, y)], fill=tuple(
                int(img.getpixel((5, y))[k] * (1 - a) + bg.getpixel((5, y))[k] * a)
                for k in range(3)))

    # Keyboard: white keys, then black keys on top.
    for p in range(kb.lo, kb.hi + 1):
        if is_black(p):
            continue
        x0, x1 = kb.x[p]
        fill = WHITE
        if p in lit:
            c = pitch_colour(p, 0.7)
            fill = tuple(int(WHITE[i] * 0.25 + c[i] * 0.75) for i in range(3))
            g.rectangle([x0 - 6, KEY_TOP - 30, x1 + 6, KEY_TOP + 20],
                        fill=c)
        d.rectangle([x0 + 1, KEY_TOP, x1 - 1, KEY_BOTTOM], fill=fill)
    bh = (KEY_BOTTOM - KEY_TOP) * 0.62
    for p in range(kb.lo, kb.hi + 1):
        if not is_black(p):
            continue
        x0, x1 = kb.x[p]
        fill = (22, 22, 30)
        if p in lit:
            fill = pitch_colour(p, 0.5)
            g.rectangle([x0 - 6, KEY_TOP - 30, x1 + 6, KEY_TOP + 20],
                        fill=fill)
        d.rectangle([x0, KEY_TOP, x1, KEY_TOP + bh], fill=fill)
    d.rectangle([MARGIN_X, KEY_TOP - 4, W - MARGIN_X, KEY_TOP], fill=GOLD)

    # Bloom: blurred glow layer added on top.
    if lit or t >= REVEAL - LOOKAHEAD:
        glow = glow.filter(ImageFilter.GaussianBlur(18))
        img = Image.fromarray(np.minimum(
            np.asarray(img, dtype=np.uint16)
            + np.asarray(glow, dtype=np.uint16), 255).astype(np.uint8))
        d = ImageDraw.Draw(img)

    # Text layers.
    if t < REVEAL:
        y = centred(d, 230, "Name this piece from its first second", F_HOOK,
                    WHITE)
        centred(d, y + 24, "Most people can't. Can you?", F_SUB, GOLD)
        if t < COUNT_START:
            a = 1 - 0.5 * ease(max(t - 1.2, 0) / 0.4)
            q = tuple(int(GOLD[i] * a + BG_TOP[i] * (1 - a)) for i in range(3))
            tw = d.textlength("?", font=F_COUNT)
            d.text(((W - tw) / 2, 610), "?", font=F_COUNT, fill=q)
        else:
            k = int(t - COUNT_START)
            num = str(3 - k) if k < 3 else "1"
            frac = (t - COUNT_START) % 1.0
            scale = 1.0 - 0.15 * ease(frac)
            fc = font("DejaVuSerif-Bold.ttf", int(F_COUNT.size * scale))
            alpha = 1 - 0.6 * ease(frac)
            col = tuple(int(GOLD[i] * alpha + BG_TOP[i] * (1 - alpha))
                        for i in range(3))
            tw = d.textlength(num, font=fc)
            d.text(((W - tw) / 2, 700 - fc.size / 2 + 60), num, font=fc,
                   fill=col)
            centred(d, 1140, "Comment your guess before the reveal", F_SUB,
                    DIM)
    else:
        k = ease((t - REVEAL) / 0.5)
        col = tuple(int(BG_TOP[i] + (WHITE[i] - BG_TOP[i]) * k)
                    for i in range(3))
        gold = tuple(int(BG_TOP[i] + (GOLD[i] - BG_TOP[i]) * k)
                     for i in range(3))
        y = 230 - 30 * (1 - k)
        y = centred(d, y, composer, F_COMPOSER, gold)
        centred(d, y + 14, title, F_TITLE, col)

    # Licence credit, small, inside the safe area.
    credit = "MIDI: Bernd Krueger, piano-midi.de (CC BY-SA 3.0 DE)"
    tw = d.textlength(credit, font=F_SMALL)
    d.text(((W - tw) / 2, KEY_BOTTOM + 18), credit, font=F_SMALL,
           fill=(120, 118, 140))

    # Fade to black at the end.
    if t > TOTAL - FADE:
        a = (t - (TOTAL - FADE)) / FADE
        img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), min(a, 1))
    return img


# ── render + QA ─────────────────────────────────────────────────────────────

def render(piece: dict, out: Path) -> dict:
    pid = piece["id"]
    title, composer = piece_title(piece)
    work = Path(tempfile.mkdtemp(prefix="quiz_"))
    try:
        notes = []
        for at in CLIP_AT:
            clip, _ = read_notes(PLAYBACK / f"{pid}_1000.mid", at)
            notes += clip
        full, lead = read_notes(PLAYBACK / f"{pid}.mid", REVEAL,
                                trim_lead=True, limit=PIECE_SECONDS)
        notes += full
        kb = Keyboard(min(n["pitch"] for n in notes) - 2,
                      max(n["pitch"] for n in notes) + 2)
        wav = build_audio(pid, lead, work)

        bg = background()
        n_frames = int(round(TOTAL * FPS))
        tmp = out / "final.tmp.mp4"
        enc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
             "-i", "-", "-i", str(wav), "-map", "0:v", "-map", "1:a",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", str(tmp)],
            stdin=subprocess.PIPE)
        for i in range(n_frames):
            frame = draw_frame(i / FPS, bg, kb, notes, title, composer)
            if i == 0:
                frame.save(out / "cover.jpg", quality=92)
            enc.stdin.write(frame.tobytes())
        enc.stdin.close()
        if enc.wait() != 0:
            raise SystemExit("ffmpeg failed")
        tmp.rename(out / "final.mp4")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"notes": len(full), "lead_trimmed_s": round(lead, 3),
            "keys": f"{kb.lo}-{kb.hi}"}


def sync_check(mp4: Path) -> list[tuple[str, bool]]:
    """Outside check that sound and picture agree: for each moment a sound
    starts (the two clips and the reveal), the first lit keyboard frame
    must be ceil(audio onset x 30), give or take one frame."""
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(mp4),
                          "-ac", "1", "-ar", "44100", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = np.abs(np.frombuffer(pcm, np.int16).astype(np.float32))
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(mp4),
                          "-vf", f"crop={W - 2 * MARGIN_X}:200:{MARGIN_X}:"
                          f"{KEY_TOP + 20},format=gray", "-f", "rawvideo",
                          "-"], capture_output=True, check=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 200 * (W - 2 * MARGIN_X))
    fr = fr.astype(np.float32)
    out = []
    for start in (*CLIP_AT, REVEAL):
        t0, t1 = start - 0.3, start + 0.6
        seg = a[int(t0 * 44100):int(t1 * 44100)]
        onset = t0 + int(np.argmax(seg > 0.1 * seg.max())) / 44100
        base = fr[int(t0 * FPS)]
        diff = np.abs(fr[int(t0 * FPS):int(t1 * FPS) + 1] - base).mean(1)
        lit = np.nonzero(diff > 0.5)[0]
        frame = int(t0 * FPS) + int(lit[0]) if len(lit) else -1
        want = round(onset * FPS)
        out.append((f"sync at {start}s: audio {onset:.3f}s, first lit frame "
                    f"{frame}, expected {want}", abs(frame - want) <= 1))
    return out


def qa(out: Path) -> tuple[bool, list[str]]:
    mp4 = out / "final.mp4"
    lines, ok = [], True
    pr = json.loads(run(["ffprobe", "-v", "error", "-count_frames",
                         "-show_streams", "-show_format", "-of", "json",
                         str(mp4)]).stdout)
    v = next(s for s in pr["streams"] if s["codec_type"] == "video")
    a = next(s for s in pr["streams"] if s["codec_type"] == "audio")
    dur = float(pr["format"]["duration"])
    frames = int(v["nb_read_frames"])
    checks = [
        ("size 1080x1920", v["width"] == W and v["height"] == H),
        ("30 fps", v["r_frame_rate"] == "30/1"),
        ("H.264 yuv420p", v["codec_name"] == "h264"
         and v["pix_fmt"] == "yuv420p"),
        ("AAC 44.1 kHz", a["codec_name"] == "aac"
         and a["sample_rate"] == "44100"),
        (f"duration 16-30 s ({dur:.2f})", 16 <= dur <= 30),
        (f"frames = duration x 30 ({frames})",
         abs(frames - round(TOTAL * FPS)) <= 1),
    ]
    p = subprocess.run(["ffmpeg", "-nostats", "-i", str(mp4), "-af",
                        "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    summary = p.stderr[p.stderr.rfind("Summary:"):]
    i_lufs = float(re.search(r"I:\s+(-?[\d.]+) LUFS", summary).group(1))
    peak = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", summary).group(1))
    checks += [
        (f"loudness -14 +/-1 LUFS ({i_lufs})", abs(i_lufs + 14) <= 1.0),
        (f"true peak <= -1 dBTP ({peak})", peak <= -1.0),
    ]
    checks += sync_check(mp4)
    for name, passed in checks:
        lines.append(f"{'PASS' if passed else 'FAIL'}  {name}")
        ok &= passed
    # Contact sheet for a human (or a model) to look at.
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf",
         f"fps=12/{dur:.2f},scale=240:-2,tile=6x2", "-frames:v", "1",
         str(out / "contact.jpg")])
    return ok, lines


def caption(piece: dict) -> str:
    title, composer = piece_title(piece)
    surname = composer.split()[-1].lower()
    surname = re.sub(r"[^a-z]", "", surname.encode("ascii", "ignore")
                     .decode()) or "classical"
    return (
        "Can you name it from the first second? Comment before the reveal.\n\n"
        f"{composer}: {title}\n\n"
        "MIDI performance by Bernd Krueger, piano-midi.de, licensed CC BY-SA "
        "3.0 DE (creativecommons.org/licenses/by-sa/3.0/de). This video is "
        "shared under the same licence.\n\n"
        f"#classicalmusic #piano #{surname} #guessthesong #musicquiz\n"
    )


def next_piece(pieces: list[dict]) -> dict:
    used = set()
    if POSTS_CSV.exists():
        with POSTS_CSV.open(newline="") as f:
            used = {r["piece"] for r in csv.DictReader(f)}
    # Famous pieces first: they get the most guesses.
    order = sorted(pieces, key=lambda p: ("famous" not in p.get("sets", []),
                                          p["id"]))
    for p in order:
        if p["id"] not in used:
            return p
    return order[len(used) % len(order)]  # all used: start the cycle again


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--piece")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--log", action="store_true",
                    help="append the post to social/posts.csv")
    args = ap.parse_args()
    for tool in ("ffmpeg", "ffprobe", "fluidsynth"):
        if not shutil.which(tool):
            sys.exit(f"{tool} is not installed")
    data = load_pieces()
    pieces = data["pieces"]
    if args.piece:
        piece = next((p for p in pieces if p["id"] == args.piece), None)
        if not piece:
            sys.exit(f"unknown piece {args.piece}")
    elif args.auto:
        piece = next_piece(pieces)
    else:
        sys.exit("give --piece <id> or --auto")

    today = dt.date.today().isoformat()
    out = Path(args.out) if args.out else (
        ROOT / "social/out" / f"{today}_{piece['id']}")
    out.mkdir(parents=True, exist_ok=True)
    info = render(piece, out)
    ok, lines = qa(out)
    (out / "caption.txt").write_text(caption(piece), encoding="utf-8")
    (out / "rights.json").write_text(json.dumps({
        "title": piece["title"]["en"], "composer": piece["composer"]["en"],
        "composition": "public domain",
        "performance_data": data["credit"],
        "derivative_midi": f"web/public/playback/{piece['id']}.mid",
        "soundfont": "GeneralUser GS (GeneralUser GS License v2.0, "
                     "no attribution required)",
        "attribution_required": True,
        "share_alike": True,
        "retrieved": today,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report = [f"piece {piece['id']}", f"render {json.dumps(info)}", *lines,
              "RESULT " + ("PASS" if ok else "FAIL")]
    (out / "report.txt").write_text("\n".join(report) + "\n")
    print("\n".join(report))
    print(f"out {out}")
    if ok and args.log:
        new = not POSTS_CSV.exists()
        with POSTS_CSV.open("a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["date", "slug", "format", "piece", "platform",
                            "url", "views_48h", "avg_watch_s",
                            "completion", "comments"])
            w.writerow([today, out.name, "quiz", piece["id"], "", "", "",
                        "", "", ""])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
