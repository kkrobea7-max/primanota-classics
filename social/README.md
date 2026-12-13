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
