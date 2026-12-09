"""Your notes (mockup A, 2026-12-09): the user pastes their own notes from the call, after Stop
and before the summary is written; the summary uses them. While their box is open, that
recording's summary waits. Afterwards the recording window has the same link, and a new
summary is written with them. Kept beside the recording as <name>.mynotes."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_screens import NOTES, _notes_window, _texts


def _box(w):
    return w.mine_box


def test_the_summary_is_told_the_users_notes():
    from localrecorder import notes, transcript
    asked = []

    def ask(system, user, max_tokens, schema=None):
        asked.append(system)
        return '{"topics":[],"todos":[],"waiting":[],"summary":"Pris avtalt."}'
    segs = [transcript.Segment(0.0, 2.0, "Me", "vi ble enige om prisen")]
    notes.analyse(segs, ask, mine="- pris 450 kr/time")
    assert "pris 450 kr/time" in asked[0]


def test_only_so_much_of_the_notes_is_read_and_the_box_says_so():
    from localrecorder import notes, states, transcript
    asked = []

    def ask(system, user, max_tokens, schema=None):
        asked.append(system)
        return '{"topics":[],"todos":[],"waiting":[],"summary":"x"}'
    long = "a" * notes.MINE_LIMIT + "END"
    notes.analyse([transcript.Segment(0.0, 2.0, "Me", "hei")], ask, mine=long)
    assert "a" * 100 in asked[0] and "END" not in asked[0]
    assert states.mine_note(long) == states.MINE_TOO_LONG and states.mine_note("kort") == ""


def test_notes_are_kept_beside_the_recording_and_follow_a_rename(tmp_path):
    from localrecorder import naming, notes
    wav = tmp_path / "2026-12-09 100000 - Call - 1A2B3C4D.wav"
    wav.write_bytes(b"RIFF")
    notes.write_mine(wav, "  - pris 450  \n")
    assert notes.read_mine(wav) == "- pris 450"
    new = naming.rename_recording(wav, "Ocab")
    assert notes.read_mine(new) == "- pris 450" and not notes.mine_path(wav).exists()


def test_the_summary_waits_while_the_notes_box_is_open():
    from localrecorder.app import App
    fake = SimpleNamespace(nt_waiting=["a.wav", "b.wav"], mine_wav="a.wav")
    assert App.next_notes(fake) == "b.wav"
    fake.mine_wav = ""
    assert App.next_notes(fake) == "a.wav"


def test_the_window_after_stop_offers_your_notes():
    from localrecorder import states
    assert states.mine_link(False) == "+ Your notes" and states.mine_link(True) == "✎ Your notes"


def test_the_recording_window_saves_notes_then_summarizes_again(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    saved = []
    w, _, wrote = _notes_window(NOTES, save_mine=saved.append)
    assert any("+ Your notes" in t for t in _texts(w.notes_scroll))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    w.edit_mine()
    _box(w).text.setPlainText("- pris 450 kr/time")
    _box(w).accept()
    assert saved == ["- pris 450 kr/time"] and wrote == [1]
    assert any("✎ Your notes" in t for t in _texts(w.notes_scroll))
    w.close()
