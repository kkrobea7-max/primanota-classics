"""The QA gate: checks a rendered file from the outside, with ffprobe,
EBU R128 loudness and a picture-against-sound sync check. Nothing here trusts
the renderer's own idea of what it drew."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np

from .core import FPS, H, W, run


def sync_check(mp4: Path, points: list[float],
               crop: tuple[int, int, int, int]) -> list[tuple[str, bool]]:
    """At each time a sound starts after silence, the first frame where the
    `crop` region (x, y, w, h) changes must be round(audio onset x 30), give
    or take one frame."""
    if not points:
        return []
    x, y, w, h = crop
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(mp4),
                          "-ac", "1", "-ar", "44100", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = np.abs(np.frombuffer(pcm, np.int16).astype(np.float32))
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(mp4),
                          "-vf", f"crop={w}:{h}:{x}:{y},format=gray",
                          "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, w * h).astype(np.float32)
    out = []
    for start in points:
        t0, t1 = start - 0.3, start + 0.6
        seg = a[int(t0 * 44100):int(t1 * 44100)]
        onset = t0 + int(np.argmax(seg > 0.1 * seg.max())) / 44100
        base = fr[int(round(t0 * FPS))]
        win = fr[int(round(t0 * FPS)):int(t1 * FPS) + 1]
        diff = np.abs(win - base).mean(1)
        lit = np.nonzero(diff > 0.5)[0]
        frame = int(round(t0 * FPS)) + int(lit[0]) if len(lit) else -1
        want = round(onset * FPS)
        out.append((f"sync at {start:.2f}s: audio {onset:.3f}s, first lit "
                    f"frame {frame}, expected {want}", abs(frame - want) <= 1))
    return out


def qa(out: Path, total: float, sync_points: list[float],
       crop: tuple[int, int, int, int], dur_range=(16, 30)
       ) -> tuple[bool, list[str]]:
    mp4 = out / "final.mp4"
    pr = json.loads(run(["ffprobe", "-v", "error", "-count_frames",
                         "-show_streams", "-show_format", "-of", "json",
                         str(mp4)]).stdout)
    v = next(s for s in pr["streams"] if s["codec_type"] == "video")
    a = next(s for s in pr["streams"] if s["codec_type"] == "audio")
    dur = float(pr["format"]["duration"])
    frames = int(v["nb_read_frames"])
    lo, hi = dur_range
    checks = [
        ("size 1080x1920", v["width"] == W and v["height"] == H),
        ("30 fps", v["r_frame_rate"] == "30/1"),
        ("H.264 yuv420p", v["codec_name"] == "h264"
         and v["pix_fmt"] == "yuv420p"),
        ("AAC 44.1 kHz", a["codec_name"] == "aac"
         and a["sample_rate"] == "44100"),
        (f"duration {lo}-{hi} s ({dur:.2f})", lo <= dur <= hi),
        (f"frames = duration x 30 ({frames})",
         abs(frames - round(total * FPS)) <= 1),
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
    checks += sync_check(mp4, sync_points, crop)
    lines, ok = [], True
    for name, passed in checks:
        lines.append(f"{'PASS' if passed else 'FAIL'}  {name}")
        ok &= passed
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf",
         f"fps=12/{dur:.2f},scale=240:-2,tile=6x2", "-frames:v", "1",
         str(out / "contact.jpg")])
    return ok, lines


def thumb_lab(path: Path) -> np.ndarray:
    """A 27x48 CIELAB thumbnail, for comparing how two videos look."""
    from PIL import Image
    im = np.asarray(Image.open(path).convert("RGB").resize((27, 48),
                                                           Image.BOX),
                    np.float32) / 255
    lin = np.where(im <= 0.04045, im / 12.92, ((im + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722],
                  [0.0193, 0.1192, 0.9505]])
    xyz = lin @ m.T / np.array([0.9505, 1.0, 1.089])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    L = 116 * f[..., 1] - 16
    A = 500 * (f[..., 0] - f[..., 1])
    B = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, A, B], -1)


def look_distance(a: Path, b: Path) -> float:
    """Mean per-pixel colour difference (CIE76 delta E) of two frames.
    About 2.3 is a just-noticeable difference; above 20 reads as a different
    design at a glance."""
    return float(np.sqrt(((thumb_lab(a) - thumb_lab(b)) ** 2).sum(-1)).mean())
