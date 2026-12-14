# Social: daily "Guess the piece" short

`make_quiz_short.py` turns any piece in `web/src/data/pieces.json` into a
21.6 s vertical video (1080x1920, 30 fps): the opening second plays twice,
a 3-2-1 countdown asks viewers to comment their guess, then the title is
revealed and the piece plays with falling notes.

It uses only what is already in this repository (derivative MIDI, the
GeneralUser GS SoundFont) plus free tools (FluidSynth, ffmpeg, Python), so it
costs nothing to run here or on GitHub Actions.

```
sudo apt-get install fluidsynth ffmpeg fonts-dejavu-core   # or brew install
pip install -r social/requirements.txt
python3 social/make_quiz_short.py --piece beethoven_fur_elise
python3 social/make_quiz_short.py --auto --log   # next unused piece, logged
```

Each run writes `final.mp4`, `cover.jpg`, `caption.txt`, `rights.json`,
`contact.jpg` and `report.txt`, and exits 1 if any check fails:

- size, frame rate, codecs, duration 16-30 s, frame count
- loudness -14 LUFS (EBU R128), true peak at or below -1 dBTP
- sync: at each of the three moments a sound starts, the first lit keyboard
  frame must match the audio onset within one frame

`.github/workflows/daily-short.yml` runs this every day at 05:00 UTC and
publishes the files as a GitHub Release, then logs the post in
`social/posts.csv`. It does not post to any social network.

Licence: the performance data is CC BY-SA 3.0 DE (Bernd Krueger,
piano-midi.de). Every video carries the credit on screen and in its caption,
and is shared under the same licence.

# Social: daily 3D "hop" short

`make_hop_short.py` renders a 20-25 s note-synced 3D short: small original
characters hop across a 3D keyboard, and a key lights up only when one lands
on it, exactly on that note (one continuous shot, no cuts). The melody
decides how many characters appear (1 for slow pieces, up to 4 for fast
ones); pieces too fast for four characters are skipped by `--auto`.

The scene is Three.js drawn by headless Chromium with software WebGL
(`social/hop/`), so it needs no GPU: about 2 minutes per video on a laptop,
a few minutes on a free GitHub runner.

```
npm ci --prefix social/hop && (cd social/hop && npx playwright install chromium)
python3 social/make_hop_short.py --piece beethoven_fur_elise
python3 social/make_hop_short.py --piece beethoven_fur_elise --preview  # 3 stills
```

Checks (exit 1 on fail): the same format and loudness checks as the quiz,
every melody note has a character, the sound lines up with the note list
(within one frame), and the first lit frame of the first and closing notes is
the frame the note starts on.

The character is `social/characters/character.glb` if present, otherwise the
built-in fairy. To make your own 3D character from a picture for free, see
`social/characters/README.md`. `.github/workflows/hop-short.yml` runs this
every day at 07:00 UTC and publishes a GitHub Release, like the quiz.
