#!/usr/bin/env python3
"""Render the note-synced 3D piano short: small characters hop across a 3D
keyboard and each key glows only when a character lands on it, exactly at
that note's onset.

The 3D scene is Three.js rendered in headless Chromium with software WebGL
(social/hop/), so it needs no GPU and runs on a free GitHub runner. The
character is the built-in original fairy, or any .glb you made once with an
image-to-3D model (see social/characters/README.md).

Timeline: 0.8 s lead-in while the characters fly in, then a 16-24 s excerpt
from the start of the piece that ends on a natural breath, the closing notes
ring and glow for 2.2 s, then a fade.

Output folder (default social/out/<date>_hop_<id>/):
  final.mp4  1080x1920, 30 fps, H.264 yuv420p, AAC 192k, -14 LUFS
  cover.jpg, caption.txt, rights.json, contact.jpg, scene.json,
  report.txt (QA results; exit code 1 on fail)

Usage:
  python3 social/make_hop_short.py --piece beethoven_fur_elise
  python3 social/make_hop_short.py --auto --log
  python3 social/make_hop_short.py --piece debussy_clair_de_lune \\
      --character social/characters/my_fairy.glb --rotate 0,0,0
  python3 social/make_hop_short.py --piece ... --preview   # 3 stills only
"""

from __future__ import annotations

import argparse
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

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pianoreel.core import (  # noqa: E402
    CREDIT, PLAYBACK, ROOT, Clip, font, load_data, mix, read_midi, run,
    short_title, synth, wrap,
)

HOP_DIR = ROOT / "social/hop"
DEFAULT_CHARACTER = ROOT / "social/characters/character.glb"
# Its own log: social/posts.csv drives the rotation of the four 2D formats,
# and a "hop" row there would reset that rotation.
POSTS_CSV = ROOT / "social/hop_posts.csv"
GOLD, WHITE = (244, 205, 120), (245, 243, 238)
F_COMPOSER = font("Inter-500.ttf", 46)
F_TITLE = font("PlayfairDisplay-700.ttf", 70)
F_SMALL = font("Inter-500.ttf", 26)
W, H, FPS = 1080, 1920, 30
LEAD = 0.8                  # characters fly in before the first note
EXCERPT = (16.0, 24.0)      # excerpt length range, cut on a breath
RING = 2.2                  # the closing notes glow this long
FADE = 1.2
GROUP = 0.035               # onsets closer than this count as one chord
MIN_GAP = 0.30              # a character needs this long between landings
SPEED = 40.0                # ...plus distance (white keys) / SPEED seconds
MAX_CHARACTERS = 4


# ── notes ───────────────────────────────────────────────────────────────────

def read_notes(path: Path) -> tuple[list[dict], float]:
    """Notes as [{t, dur, pitch, vel}] from the first note, and the time of
    that first note in the file."""
    ns = read_midi(path)
    lead = ns[0].t if ns else 0.0
    return [{"t": n.t - lead, "dur": n.dur, "pitch": n.pitch, "vel": n.vel}
            for n in ns], lead


def centred(d: ImageDraw.ImageDraw, y: float, text: str, f, fill,
            max_w: int = W - 2 * 150) -> float:
    """Draw wrapped, centred text; returns the y below it."""
    lh = f.size * 1.18
    lines = wrap(d, text, f, max_w)
    for i, line in enumerate(lines):
        tw = d.textlength(line, font=f)
        d.text(((W - tw) / 2, y + i * lh), line, font=f, fill=fill)
    return y + len(lines) * lh


BLACK_PC = {1, 3, 6, 8, 10}


def key_x(p: int) -> float:
    """Horizontal key position in white-key widths (matches scene.js)."""
    whites = sum(1 for q in range(21, p) if q % 12 not in BLACK_PC)
    return whites - 0.5 if p % 12 in BLACK_PC else float(whites)


def groups_of(notes: list[dict]) -> list[list[dict]]:
    out: list[list[dict]] = []
    for n in notes:
        if out and n["t"] - out[-1][0]["t"] < GROUP:
            out[-1].append(n)
        else:
            out.append([n])
    return out


def choose_excerpt(notes: list[dict]) -> float:
    """End time: the onset group in the allowed window followed by the
    longest pause (a breath), so the clip ends on a phrase ending."""
    gs = groups_of(notes)
    best, best_gap = None, -1.0
    for i, g in enumerate(gs[:-1]):
        t = g[0]["t"]
        if not (EXCERPT[0] - LEAD - RING <= t <= EXCERPT[1] - LEAD - RING):
            continue
        gap = gs[i + 1][0]["t"] - t
        # Prefer later endings slightly when pauses are similar.
        score = gap + 0.01 * t
        if score > best_gap:
            best, best_gap = t, score
    if best is None:  # short piece: use it whole
        best = gs[-1][0]["t"]
    return best


def assign(groups: list[list[dict]], k: int) -> tuple[list[dict], int]:
    """Greedy: give each melody note (top of its group) to the nearest
    character that can reach it in time. The closing group gives one note
    to every character that can reach it. Returns (visible notes, dropped)."""
    last: list[tuple[float, float] | None] = [None] * k
    vis, dropped = [], 0
    for gi, g in enumerate(groups):
        final = gi == len(groups) - 1
        cands = sorted({n["pitch"]: n for n in g}.values(),
                       key=lambda n: -n["pitch"])
        if not final:
            cands = cands[:1]
        else:  # closing chord: the top notes within an octave, so they fit
            cands = [n for n in cands if n["pitch"] >= cands[0]["pitch"] - 12]
        taken: set[int] = set()
        for n in cands:
            x, t = key_x(n["pitch"]), n["t"]
            best, cost = None, math.inf
            for f in range(k):
                if f in taken:
                    continue
                if last[f] is None:
                    c = 50.0 + f  # prefer reusing a character already out
                else:
                    lt, lx = last[f]
                    if t - lt < MIN_GAP + abs(x - lx) / SPEED:
                        continue
                    c = abs(x - lx)
                if c < cost:
                    best, cost = f, c
            if best is None:
                if not final or n is cands[0]:
                    dropped += 1
                continue
            taken.add(best)
            last[best] = (t, x)
            vis.append({**n, "f": best, "final": final})
    return vis, dropped


def plan_notes(notes: list[dict]) -> dict:
    end = choose_excerpt(notes)
    notes = [n for n in notes if n["t"] <= end + 1e-6]
    groups = groups_of(notes)
    best = None
    for k in range(1, MAX_CHARACTERS + 1):
        vis, dropped = assign(groups, k)
        if best is None or dropped < best[2]:
            best = (k, vis, dropped)
        if dropped == 0:
            break
    k, vis, dropped = best
    used = sorted({n["f"] for n in vis})
    remap = {f: i for i, f in enumerate(used)}
    for n in vis:
        n["f"] = remap[n["f"]]
    return {"notes": notes, "visible": vis, "characters": len(used),
            "dropped": dropped, "melody_notes": len(groups),
            "final_t": groups[-1][0]["t"]}


# ── audio + overlay ─────────────────────────────────────────────────────────

def build_audio(pid: str, lead: float, end: float, duration: float,
                work: Path) -> Path:
    full = synth(PLAYBACK / f"{pid}.mid", work / "full.wav")
    stop = end + RING + 0.4  # let the closing notes ring, then cut
    # Placed sample-exactly by pianoreel's numpy mixer, then -14 LUFS.
    return mix([Clip(full, at=LEAD, src_start=lead, length=stop,
                     fade_out=0.6)], duration, work, fade=FADE)


def overlay(title: str, composer: str, path: Path) -> None:
    """Title at the top and the licence credit at the bottom, both inside
    the safe area (top ~150 px, bottom ~350 px are covered by the apps)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shade = Image.new("L", (1, H))
    for y in range(H):
        a = max(0.0, 1 - y / 680) * 160
        shade.putpixel((0, y), int(min(a, 200)))
    img.putalpha(shade.resize((W, H)))
    d = ImageDraw.Draw(img)
    y = centred(d, 190, composer, F_COMPOSER, GOLD + (255,))
    y = centred(d, y + 12, title, F_TITLE, WHITE + (255,))
    # Credit under the title: the keys below are too bright to read it on.
    credit = CREDIT
    tw = d.textlength(credit, font=F_SMALL)
    d.text(((W - tw) / 2, y + 16), credit, font=F_SMALL,
           fill=(200, 196, 220, 230))
    img.save(path)


# ── QA ──────────────────────────────────────────────────────────────────────

def first_glow_frame(mp4: Path, t: float) -> int:
    """Outside check on the picture: the frame near t where the most pixels
    brighten sharply (a key lighting up under a character)."""
    t0 = max(t - 0.25, 0)
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-ss", f"{t0:.3f}", "-i", str(mp4),
         "-t", "0.5", "-vf", "scale=270:480,format=gray", "-f", "rawvideo",
         "-"], capture_output=True, check=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 270 * 480).astype(np.int16)
    gain = ((fr[1:] - fr[:-1]) > 18).sum(1)
    return round(t0 * FPS) + 1 + int(np.argmax(gain))


def audio_lag(mp4: Path, onsets: list[float]) -> float:
    """Outside check on the sound: shift (s) that best lines the audio's
    note attacks up with the note list. 0 means sound and notes agree."""
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(mp4),
                          "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(pcm, np.int16).astype(np.float32)
    hop = 40  # 5 ms
    n = len(a) // hop
    env = np.sqrt((a[:n * hop].reshape(n, hop) ** 2).mean(1)) + 1
    flux = np.maximum(np.diff(np.log(env), prepend=0), 0)
    pulse = np.zeros(n)
    for t in onsets:
        i = int(round(t / 0.005))
        if i < n:
            pulse[i] = 1
    lags = range(-60, 61)  # +-0.3 s
    score = [float(np.dot(np.roll(pulse, k), flux)) for k in lags]
    return lags[int(np.argmax(score))] * 0.005


def qa(out: Path, duration: float, events: list[tuple[str, float]],
       onsets: list[float], plan: dict) -> tuple[bool, list[str]]:
    mp4 = out / "final.mp4"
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
         abs(frames - round(duration * FPS)) <= 1),
        (f"every melody note has a character ({plan['dropped']} of "
         f"{plan['melody_notes']} left audio-only)",
         plan["dropped"] <= 0.1 * plan["melody_notes"]),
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
    lag = audio_lag(mp4, onsets)
    checks.append((f"sound vs notes offset {lag * 1000:+.0f} ms",
                   abs(lag) <= 1 / FPS))
    for name, t in events:
        seen = first_glow_frame(mp4, t)
        want = math.ceil(t * FPS - 1e-6)
        checks.append((f"glow {name}: note {t:.3f}s, first lit frame {seen},"
                       f" expected {want}", abs(seen - want) <= 1))
    lines, ok = [], True
    for name, passed in checks:
        lines.append(f"{'PASS' if passed else 'FAIL'}  {name}")
        ok &= passed
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf",
         f"fps=12/{dur:.2f},scale=240:-2,tile=6x2", "-frames:v", "1",
         str(out / "contact.jpg")])
    return ok, lines


# ── main ────────────────────────────────────────────────────────────────────

def caption(piece: dict) -> str:
    title, composer = piece["title"]["en"], piece["composer"]["en"]
    surname = re.sub(r"[^a-z]", "", composer.split()[-1].lower().encode(
        "ascii", "ignore").decode()) or "classical"
    return (
        "Every key lights up only when she lands on it. Watch the melody "
        "hop by.\n\n"
        f"{composer}: {title}\n\n"
        "MIDI performance by Bernd Krueger, piano-midi.de, licensed CC BY-SA "
        "3.0 DE (creativecommons.org/licenses/by-sa/3.0/de). This video is "
        "shared under the same licence.\n\n"
        f"#classicalmusic #piano #{surname} #pianotok #3danimation\n"
    )


def next_piece(pieces: list[dict]) -> dict:
    used = set()
    if POSTS_CSV.exists():
        with POSTS_CSV.open(newline="") as f:
            used = {r["piece"] for r in csv.DictReader(f)
                    if r.get("format") == "hop"}
    order = sorted(pieces, key=lambda p: ("famous" not in p.get("sets", []),
                                          p["id"]))
    # Skip virtuoso pieces whose melody moves faster than four characters
    # can follow (more than 10% of it would sound with no key lit).
    fits = [p for p in order if hoppable(p["id"])]
    for p in fits:
        if p["id"] not in used:
            return p
    return fits[len(used) % len(fits)]


def hoppable(pid: str) -> bool:
    notes, _ = read_notes(PLAYBACK / f"{pid}.mid")
    plan = plan_notes(notes)
    return plan["dropped"] <= 0.1 * plan["melody_notes"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--piece")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--character", help=".glb file (default: "
                    "social/characters/character.glb if present, otherwise "
                    "the built-in fairy)")
    ap.add_argument("--rotate",
                    help="x,y,z degrees to stand a .glb upright facing you "
                    "(default: \"rotate\" in character.json, else 0,0,0)")
    ap.add_argument("--height", type=float,
                    help="character height in white-key widths (default: "
                    "\"height\" in character.json, else 1.4)")
    ap.add_argument("--preview", action="store_true",
                    help="only write three stills (fast check of a .glb)")
    ap.add_argument("--log", action="store_true")
    args = ap.parse_args()
    for tool in ("ffmpeg", "ffprobe", "fluidsynth", "node"):
        if not shutil.which(tool):
            sys.exit(f"{tool} is not installed")
    if not (HOP_DIR / "node_modules/three").exists():
        sys.exit("run: npm ci --prefix social/hop && "
                 "npx --prefix social/hop playwright install chromium")
    data = load_data()
    pieces = data["pieces"]
    if args.piece:
        piece = next((p for p in pieces if p["id"] == args.piece), None)
        if not piece:
            sys.exit(f"unknown piece {args.piece}")
    elif args.auto:
        piece = next_piece(pieces)
    else:
        sys.exit("give --piece <id> or --auto")
    pid = piece["id"]
    title, composer = short_title(piece), piece["composer"]["en"]

    notes, lead = read_notes(PLAYBACK / f"{pid}.mid")
    plan = plan_notes(notes)
    end = plan["final_t"]
    duration = math.ceil((LEAD + end + RING + 0.5) * FPS) / FPS
    fade_start = duration - FADE

    character = Path(args.character) if args.character else (
        DEFAULT_CHARACTER if DEFAULT_CHARACTER.exists() else None)

    today = dt.date.today().isoformat()
    out = Path(args.out) if args.out else (
        ROOT / "social/out" / f"{today}_hop_{pid}")
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="hop_"))
    try:
        scene = {
            "width": W, "height": H, "fps": FPS, "duration": duration,
            "lead": LEAD, "final": LEAD + end, "fadeStart": fade_start,
            "fairies": plan["characters"], "seed": sum(map(ord, pid)),
            "centre": round(sum(n["pitch"] for n in plan["visible"])
                            / len(plan["visible"])),
            "notes": [{"t": round(LEAD + n["t"], 4),
                       "dur": round(n["dur"], 4), "pitch": n["pitch"],
                       "f": n["f"], "final": n["final"]}
                      for n in plan["visible"]],
            "character": None,
        }
        if character:
            shutil.copy(character, work / "character.glb")
            # Settings saved next to the model (character.json) are used
            # unless given on the command line.
            meta = character.with_suffix(".json")
            saved = json.loads(meta.read_text()) if meta.exists() else {}
            rotate = ([float(v) for v in args.rotate.split(",")]
                      if args.rotate else saved.get("rotate", [0, 0, 0]))
            scene["character"] = {
                "url": "/work/character.glb",
                "height": args.height or saved.get("height", 1.4),
                "rotate": rotate}
        (work / "scene.json").write_text(json.dumps(scene))
        shutil.copy(work / "scene.json", out / "scene.json")
        render = ["node", str(HOP_DIR / "render.mjs"), "--data",
                  str(work / "scene.json")]

        if args.preview:
            vis = plan["visible"]
            ts = [LEAD + vis[0]["t"] + 0.02,
                  LEAD + vis[len(vis) // 2]["t"] + 0.02, LEAD + end + 0.3]
            subprocess.run(render + ["--stills", ",".join(f"{t:.3f}"
                                                          for t in ts),
                                     "--out", str(out / "preview")],
                           check=True)
            print(f"out {out}")
            return 0

        wav = build_audio(pid, lead, end, duration, work)
        overlay(title, composer, work / "overlay.png")
        subprocess.run(render + ["--out", str(work / "scene.mp4")],
                       check=True)
        tmp = out / "final.tmp.mp4"
        run(["ffmpeg", "-y", "-loglevel", "error", "-i",
             str(work / "scene.mp4"), "-loop", "1", "-i",
             str(work / "overlay.png"), "-i", str(wav), "-filter_complex",
             f"[0:v][1:v]overlay=0:0:shortest=1,"
             f"fade=t=out:st={fade_start:.3f}:d={FADE}[v]",
             "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset",
             "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
             "-c:a", "aac", "-b:a", "192k", "-t", f"{duration:.3f}",
             "-movflags", "+faststart", str(tmp)])
        tmp.rename(out / "final.mp4")
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss",
             f"{LEAD + plan['visible'][0]['t'] + 0.1:.3f}", "-i",
             str(out / "final.mp4"), "-frames:v", "1", "-q:v", "2",
             str(out / "cover.jpg")])
    finally:
        shutil.rmtree(work, ignore_errors=True)

    events = [("first note", LEAD + plan["visible"][0]["t"]),
              ("closing notes", LEAD + end)]
    onsets = sorted({round(LEAD + n["t"], 4) for n in plan["notes"]})
    ok, lines = qa(out, duration, events, onsets, plan)
    (out / "caption.txt").write_text(caption(piece),
                                     encoding="utf-8")
    (out / "rights.json").write_text(json.dumps({
        "title": piece["title"]["en"], "composer": piece["composer"]["en"],
        "composition": "public domain",
        "performance_data": data["credit"],
        "derivative_midi": f"web/public/playback/{pid}.mid",
        "soundfont": "GeneralUser GS (GeneralUser GS License v2.0, "
                     "no attribution required)",
        "character": (f"{character.name} (see social/characters/README.md "
                      "for its source image and model licence)")
        if character else "built-in original fairy (this repository)",
        "attribution_required": True, "share_alike": True,
        "retrieved": today,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    info = {"characters": plan["characters"],
            "landings": len(plan["visible"]),
            "excerpt_s": round(end, 2), "duration_s": duration,
            "character": character.name if character else "built-in fairy"}
    report = [f"piece {pid}", f"render {json.dumps(info)}", *lines,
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
            w.writerow([today, out.name, "hop", pid, "", "", "", "", "", ""])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
