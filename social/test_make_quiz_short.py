"""Fast checks for the quiz-short renderer (no rendering)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import make_quiz_short as m  # noqa: E402


def test_keyboard_covers_notes_and_ends_on_white_keys():
    kb = m.Keyboard(61, 66)
    assert not m.is_black(kb.lo) and not m.is_black(kb.hi)
    assert kb.hi - kb.lo >= 24
    assert all(p in kb.x for p in range(61, 67))


def test_every_piece_has_its_playback_files():
    for p in m.load_pieces()["pieces"]:
        for suffix in ("", "_1000"):
            assert (m.PLAYBACK / f"{p['id']}{suffix}.mid").exists(), p["id"]


def test_famous_pieces_come_first(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "POSTS_CSV", tmp_path / "posts.csv")
    pieces = m.load_pieces()["pieces"]
    assert "famous" in m.next_piece(pieces)["sets"]


def test_caption_credits_the_midi_source():
    piece = m.load_pieces()["pieces"][0]
    c = m.caption(piece)
    assert "Bernd Krueger" in c and "CC BY-SA 3.0 DE" in c
