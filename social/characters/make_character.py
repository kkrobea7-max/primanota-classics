#!/usr/bin/env python3
"""Turn one picture of an original character into a .glb for the hop short,
with TripoSR (MIT licence, code and weights). Runs on a CPU in a few
minutes, so it works in a free GitHub Actions job; a GPU (free Colab) is
faster but not needed.

  python3 social/characters/make_character.py social/characters/source/fairy.png \\
      --triposr ../TripoSR-3d --out social/characters/character.glb

Steps: remove the background (rembg), run TripoSR, extract the mesh with
vertex colours, turn it Y-up facing +Z (the convention scene.js expects),
shrink it to at most --faces triangles so four copies stay light in a
software renderer, export .glb and write <out>.json with where it came from.

Check the result with:
  python3 social/make_hop_short.py --piece beethoven_fur_elise --preview \\
      --character social/characters/character.glb
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--triposr", required=True,
                    help="path to a checkout of TripoSR (e.g. the TripoSR-3d fork)")
    ap.add_argument("--out", default="social/characters/character.glb")
    ap.add_argument("--mc-resolution", type=int, default=256)
    ap.add_argument("--faces", type=int, default=30000)
    ap.add_argument("--foreground-ratio", type=float, default=0.85)
    ap.add_argument("--yaw", type=float, default=0.0,
                    help="extra turn (degrees) if the model faces away")
    args = ap.parse_args()

    sys.path.insert(0, str(Path(args.triposr).resolve()))
    import rembg
    import torch
    import trimesh
    from PIL import Image
    from tsr.system import TSR
    from tsr.utils import remove_background, resize_foreground

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    t0 = time.time()
    model = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml",
                                weight_name="model.ckpt")
    model.renderer.set_chunk_size(8192)
    model.to(device)

    image = remove_background(Image.open(args.image), rembg.new_session())
    image = resize_foreground(image, args.foreground_ratio)
    arr = np.array(image).astype(np.float32) / 255.0
    arr = arr[:, :, :3] * arr[:, :, 3:4] + (1 - arr[:, :, 3:4]) * 0.5
    image = Image.fromarray((arr * 255.0).astype(np.uint8))

    with torch.no_grad():
        codes = model([image], device=device)
    mesh = model.extract_mesh(codes, True, resolution=args.mc_resolution)[0]

    # TripoSR's own viewer orientation (tsr.utils.to_gradio_3d_orientation)
    # makes it Y-up; the extra half turn makes it face +Z, toward the camera.
    rot = trimesh.transformations.rotation_matrix
    mesh.apply_transform(rot(-np.pi / 2, [1, 0, 0]))
    mesh.apply_transform(rot(np.pi / 2, [0, 1, 0]))
    mesh.apply_transform(rot(np.radians(180 + args.yaw), [0, 1, 0]))

    if len(mesh.faces) > args.faces:
        try:
            import fast_simplification
            colours = mesh.visual.vertex_colors
            v, f = fast_simplification.simplify(
                mesh.vertices, mesh.faces,
                target_reduction=1 - args.faces / len(mesh.faces))
            # Carry colours over from the nearest original vertex.
            _, idx = trimesh.proximity.ProximityQuery(mesh).vertex(v)
            mesh = trimesh.Trimesh(v, f, vertex_colors=colours[idx],
                                   process=False)
        except ImportError:
            print("fast-simplification not installed: keeping all "
                  f"{len(mesh.faces)} faces")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(out)
    src = Path(args.image)
    info = {
        "source_image": str(src),
        "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
        "model": "stabilityai/TripoSR (MIT licence)",
        "code": "TripoSR (MIT licence), github.com/VAST-AI-Research/TripoSR",
        "device": device,
        "faces": int(len(mesh.faces)),
        "seconds": round(time.time() - t0, 1),
        "made": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "note": "Only use pictures of characters you own or made; the 3D "
                "model inherits the rights of the picture.",
    }
    out.with_suffix(".json").write_text(json.dumps(info, indent=2) + "\n")
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
