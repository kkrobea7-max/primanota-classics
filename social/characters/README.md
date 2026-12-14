# 3D characters for the hop short

`make_hop_short.py` uses `social/characters/character.glb` when it exists,
otherwise the built-in original fairy drawn in `social/hop/scene.js`. You make
the `.glb` **once** from a picture of your own character. After that, every
daily video reuses it on a CPU, so nothing ever needs a paid GPU.

Only use pictures of characters you own or made yourself. The 3D model
carries the rights of the picture, and a well-known character would also
get the video flagged.

## Which image-to-3D model

| | TripoSR (`TripoSR-3d`) | TRELLIS.2 (`TRELLIS.2-3d`) | Hunyuan3D-2 (`Hunyuan3D-2`) |
|---|---|---|---|
| Quality | Good shape, soft vertex colours | Best: sharp shape, full PBR textures | Very good shape and textures |
| Hardware | **Runs on a CPU** (minutes); 6 GB GPU optional | NVIDIA GPU with 24 GB+ | 6 GB GPU for shape, 16 GB with textures |
| Free way to run it | **The "Make 3D character" workflow here** (free GitHub runner) | Microsoft's free Hugging Face demo (daily GPU quota) | Tencent's free Hugging Face demo, or free Colab T4 |
| Licence | MIT (code and weights) | MIT (code and weights) | Tencent community licence: **not licensed in the EU, UK or South Korea**; commercial use over 1M monthly users needs a separate licence |
| Automatable for $0 | Yes, fully | By hand in the browser only | By hand in the browser only |

**Recommendation:** use TripoSR for the automated route (it is the only one
that runs on a free runner). For a "hero" character with crisper detail, make
it once in the free TRELLIS.2 demo, download the `.glb` and commit it here as
`character.glb`. Hunyuan3D-2 is good too, but check its licence covers where
you live before using it.

## Route 1: free GitHub runner (TripoSR, automatic)

1. Commit a picture to `social/characters/source/` (a single character,
   full body, facing the camera, plain background, PNG or JPG). The included
   `fairy.png` is a picture of the built-in fairy you can test with.
2. In GitHub go to Actions, then "Make 3D character", then "Run workflow",
   and give the picture's path.
3. After about 10 minutes it commits `character.glb`, `character.json`
   (where it came from) and `character_front.png`. The run's "character"
   download also has side and back views and three preview frames of a short.
4. If the front view shows the character's back, run it again with yaw 180.

## Route 2: free web demo (TRELLIS.2 or Hunyuan3D-2, by hand)

1. Open the free demo (huggingface.co/spaces/microsoft/TRELLIS.2, or
   huggingface.co/spaces/tencent/Hunyuan3D-2), upload your picture, generate,
   and download the GLB.
2. Keep it under about 10 MB (lower the texture size or "decimation target"
   in the demo if needed); four copies are drawn every frame on a CPU.
3. Commit it as `social/characters/character.glb` and check it:

```
python3 social/make_hop_short.py --piece beethoven_fur_elise --preview \
    --character social/characters/character.glb
```

   If it lies down or faces away, try `--rotate 0,180,0` (x,y,z degrees)
   until it stands facing you, then save that in
   `social/characters/character.json` as `{"rotate": [0, 180, 0]}` so the
   daily workflow uses it too (`"height": 1.6` makes it bigger).

## How the character moves

Image-to-3D models give a still statue, not a rigged puppet, so the short
animates the whole model: squash on landing, stretch in the air, a lean in
the direction of travel and a turn toward the next key. This reads well for
small, cute characters. The built-in fairy also flaps her wings.
