"""Tests for the hop short's note planning (no rendering)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_hop_short as m  # noqa: E402
from make_quiz_short import PLAYBACK, read_notes  # noqa: E402


def test_key_x_matches_scene_js():
    # scene.js: white keys at their white index from A0, black keys halfway.
    assert m.key_x(21) == 0          # A0
    assert m.key_x(22) == 0.5        # A#0
    assert m.key_x(23) == 1          # B0
    assert m.key_x(60) == 23         # C4
    assert m.key_x(61) == 23.5       # C#4
    assert m.key_x(108) == 51        # C8


def test_every_landing_is_reachable():
    notes, _ = read_notes(PLAYBACK / "beethoven_fur_elise.mid", 0.0,
                          trim_lead=True)
    plan = m.plan_notes(notes)
    assert 1 <= plan["characters"] <= m.MAX_CHARACTERS
    assert plan["dropped"] == 0
    last = {}
    for n in sorted(plan["visible"], key=lambda n: n["t"]):
        if n["f"] in last:
            t, x = last[n["f"]]
            need = m.MIN_GAP + abs(m.key_x(n["pitch"]) - x) / m.SPEED
            assert n["t"] - t >= need - 1e-9
        last[n["f"]] = (n["t"], m.key_x(n["pitch"]))


def test_excerpt_length_in_range():
    for pid in ("beethoven_fur_elise", "chopin_etude_op10_no12"):
        notes, _ = read_notes(PLAYBACK / f"{pid}.mid", 0.0, trim_lead=True)
        end = m.plan_notes(notes)["final_t"]
        total = m.LEAD + end + m.RING + 0.5
        assert 16 <= total <= 30, (pid, total)
