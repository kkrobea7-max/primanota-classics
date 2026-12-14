"""Fast checks for the four formats (no video rendering)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytest  # noqa: E402

from pianoreel import schedule  # noqa: E402
from pianoreel.core import (PLAYBACK, Keyboard, is_black, load_data,  # noqa: E402
                            read_midi, runs, font)
from pianoreel.formats import chord, fairy, learn, quiz  # noqa: E402
from pianoreel.harmony import profile  # noqa: E402
from pianoreel.looks import LOOKS, contrast  # noqa: E402
from pianoreel.score import score_notes  # noqa: E402

PIECES = load_data()["pieces"]


def test_every_piece_has_its_playback_files():
    for p in PIECES:
        for suffix in ("", "_1000"):
            assert (PLAYBACK / f"{p['id']}{suffix}.mid").exists(), p["id"]


def test_keyboard_covers_notes_and_ends_on_white_keys():
    kb = Keyboard(61, 66)
    assert not is_black(kb.lo) and not is_black(kb.hi)
    assert kb.hi - kb.lo >= 24
    assert all(p in kb.x for p in range(61, 67))


@pytest.mark.parametrize("name", list(LOOKS))
def test_text_is_readable_on_every_look(name):
    lk = LOOKS[name]
    for stop in lk.c_bg:
        assert contrast(lk.c_text, stop) >= 4.5, (name, "text")
        assert contrast(lk.c_dim, stop) >= 3.0, (name, "dim")


def test_looks_differ_in_more_than_colour():
    combos = {(lk.background, lk.notes, lk.keys, lk.display) for lk in LOOKS.values()}
    assert len(combos) == len(LOOKS)
    assert len({lk.background for lk in LOOKS.values()}) >= 10
    assert len({lk.display for lk in LOOKS.values()}) >= 10


def test_sharps_and_flats_always_have_a_glyph():
    for lk in LOOKS.values():
        for name in (lk.display, lk.body):
            for text, f in runs("C♯ D♭ ♭II⁶", font(name, 40)):
                assert "Noto" in f.path or "♯" not in text and "♭" not in text


def test_schedule_rotates_formats_and_never_repeats_a_look_within_a_week():
    rows = []
    for day in range(120):
        fmt = schedule.next_format(rows)
        mod = {"quiz": quiz, "chord": chord, "learn": learn, "fairy": fairy}[fmt]
        pick = schedule.choose(fmt, mod.items(), list(LOOKS), mod.LAYOUTS,
                               mod.HOOKS, rows, f"2027-01-{day:03d}")
        rows.append({"format": fmt, **{k: str(v) for k, v in pick.items()}})
    looks = [r["look"] for r in rows]
    for i in range(len(looks)):
        assert looks[i] not in looks[max(0, i - 7):i]
    assert set(looks[:14]) == set(LOOKS)
    fmts = [r["format"] for r in rows[:8]]
    assert fmts == ["quiz", "chord", "learn", "fairy"] * 2
    quiz_layouts = [r["layout"] for r in rows if r["format"] == "quiz"][:4]
    assert sorted(quiz_layouts) == sorted(quiz.LAYOUTS)


@pytest.mark.parametrize("m", chord.moments(), ids=lambda m: m["id"])
def test_chord_tones_really_sound_at_the_moment(m):
    notes = read_midi(PLAYBACK / f"{m['piece']}.mid")
    v = profile(notes, m["at"], min(m["until"], m["at"] + 1.2))
    top = set(v.argsort()[::-1][:len(m["pcs"])])
    assert top == set(m["pcs"]), (m["id"], top)
    assert len(m["names"]) == len(m["pcs"]) and len(m["why"]) == 2
    assert m["start"] < m["at"] < m["until"] <= m["end"]


@pytest.mark.parametrize("m", chord.moments(), ids=lambda m: m["id"])
def test_plain_version_only_moves_chord_tones(m):
    notes = read_midi(PLAYBACK / f"{m['piece']}.mid")
    plain = chord.apply_edits(notes, m)
    moved = [(a, b) for a, b in zip(notes, plain) if a.pitch != b.pitch]
    assert moved
    for a, b in moved:
        assert a.pitch % 12 in m["pcs"] and abs(a.pitch - b.pitch) <= 2
        assert m["at"] - 0.05 <= a.t < m["until"]


@pytest.mark.parametrize("p", PIECES, ids=lambda p: p["id"])
def test_fairies_touch_every_visible_note(p):
    notes = read_midi(PLAYBACK / f"{p['id']}.mid")
    lead = notes[0].t
    vis = fairy.melody([n for n in notes if n.t < lead + fairy.EXCERPT])
    k, who, forced = fairy.assign(vis)
    assert 1 <= k <= 4 and len(who) == len(vis)


@pytest.mark.parametrize("p", PIECES, ids=lambda p: p["id"])
def test_score_openings_parse_with_hands_and_fingers(p):
    sn, total = score_notes(p)
    assert sn and total > 0
    fingers = learn._fill_fingers(sn, [0] * len(sn))
    assert all(1 <= f <= 5 for f in fingers)
    assert {n["hand"] for n in sn} <= {"R", "L"}


def test_quiz_choices_have_one_right_answer():
    import random
    p = next(x for x in PIECES if x["id"] == "beethoven_fur_elise")
    opts = quiz.decoys(p, random.Random(1)) + [quiz.answer_label(p)]
    assert len(set(opts)) == 3 and opts.count(quiz.answer_label(p)) == 1


def test_blanks_hide_letters_but_keep_shape():
    assert quiz.blanks("Für Elise", 1) == "F _ _   E _ _ _ _"
