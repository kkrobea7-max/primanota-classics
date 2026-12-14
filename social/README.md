# Social: four daily piano-short formats, fourteen looks

Everything renders from what is already in this repository (derivative
MIDI, opening-bar score data, the GeneralUser GS SoundFont) with free tools
(FluidSynth, ffmpeg, Python), so it costs nothing to run here or on GitHub
Actions. Every video is 1080x1920, 30 fps, 16-30 s, -14 LUFS.

| Format | What happens | Layouts | Material |
| --- | --- | --- | --- |
| `quiz` Guess the piece | The opening second plays twice, viewers comment a guess, then the reveal | countdown, ring timer, letter blanks, A/B/C choice | 46 pieces |
| `chord` The chord that makes it cry | One expressive chord, heard **without** it and **with** it, then named and explained | big keys, grand staff, chord wheel | 6 checked moments (`pianoreel/data/moments.json`) |
| `learn` Learn the first bar | The opening bars slowly with finger numbers, then at tempo | written staff with cursor, hand diagrams, note cards | 46 pieces |
| `fairy` Fairies on the keys | Tiny original light creatures hop across a perspective keyboard, landing on each melody note as it sounds | low, high or straight-on camera; sprite, star or wisp | 46 pieces |

**Looks.** `pianoreel/looks.py` holds 14 complete art directions (palette,
headline and body typefaces, a moving background, note style, keyboard
style, text motion): Velvet & gold, Paper & ink, Neon grid, Nocturne,
Emerald salon, Ember, Arctic, Sepia archive, Lavender haze, Noir, Sunset,
Bauhaus, Rose quartz, Chalkboard. Any format can wear any look, so there are
14 x 13 layouts x 23 hook lines to draw from before counting pieces.

**No repeats.** `pianoreel/schedule.py` reads `posts.csv`: formats rotate,
a look is never reused within 7 posts (all 14 come round before any
repeats), layouts and hooks take turns within a format, and items are not
repeated until the list runs out.

```
sudo apt-get install fluidsynth ffmpeg        # or brew install
pip install -r social/requirements.txt
python3 social/make_short.py --list
python3 social/make_short.py --auto --log     # what the daily job runs
python3 social/make_short.py --format chord --item moonlight-neapolitan \
    --look paper-ink --layout staff
python3 social/lookbook.py                     # every format in every look
python3 -m pytest -q social/test_pianoreel.py
```

Each run writes `final.mp4`, `cover.jpg`, `caption.txt`, `rights.json`,
`plan.json`, `contact.jpg` and `report.txt`, and exits 1 if any check fails.

## Checks (an outside judge for every file)

- ffprobe: size, frame rate, codecs, duration 16-30 s, frame count
- EBU R128: -14 LUFS, true peak at or below -1 dBTP
- sync: at every moment a sound starts after silence, the first lit
  keyboard frame must match the audio onset within one frame
- tests: text contrast at least 4.5:1 on every look; chord tones really
  dominate the sound at each chord moment; the "without it" version only
  moves chord tones; fairies touch every visible note in all 46 pieces;
  no look repeats within a week over 120 simulated posts
- `lookbook.py`: the two most similar looks must differ more (in CIE delta E)
  than a typical pair of posts made from one template

## Where the content comes from

- Chord moments were found with `pianoreel/harmony.py` (pitch-class
  profiles matched to chord templates, named against the piece's key) and
  checked by hand. DCML's expert labels would be the gold standard to check
  against; their corpus repositories are not in this fork.
- Fingering is pianoplayer's suggestion (the engine bach-to-basics uses);
  octaves and chords it leaves blank get the standard outer fingers.

## Licences

The performance data is CC BY-SA 3.0 DE (Bernd Krueger, piano-midi.de).
Every video carries the credit on screen and in its caption, and is shared
under the same licence. The SoundFont is GeneralUser GS (no attribution
required). Fonts in `pianoreel/fonts` are under the SIL Open Font License
1.1 (`pianoreel/fonts/OFL.txt`).

# 3D hop short (`make_hop_short.py`)

A 3D version of the fairy idea: small characters hop across a real 3D
keyboard and a key lights up only when one lands on it, on the frame the note
starts. It's one continuous shot, and the camera follows the melody. It is a
separate daily video (`.github/workflows/hop-short.yml`, 07:00 UTC) with its
own log, `social/hop_posts.csv`, so it does not disturb the rotation above.

The scene is Three.js drawn by headless Chromium with software WebGL
(`social/hop/`), so it needs no GPU: about 2 minutes per video on 4 cores.
The characters are the built-in fairy, or your own 3D model made once from a
picture for free (`social/characters/README.md`).

```
npm ci --prefix social/hop && (cd social/hop && npx playwright install chromium)
python3 social/make_hop_short.py --piece beethoven_fur_elise
python3 social/make_hop_short.py --auto --log        # what the daily job runs
python3 social/make_hop_short.py --piece beethoven_fur_elise --preview  # 3 stills
```

The checks are the same format and loudness checks as above. On top of
those: every melody note has a character, the sound matches the note list
within one frame, and the first lit frame of the first and closing notes is
the frame the note starts on. `--auto` skips the 12 virtuoso pieces whose
melody is too fast for four characters.
