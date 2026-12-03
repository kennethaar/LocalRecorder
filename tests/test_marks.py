"""Mark this: while recording, mark a moment you need; the transcript shows it at that time."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from localrecorder import marks, naming, states, transcript


def test_the_panel_offers_mark_this_beside_tell_the_others_and_counts():
    assert states.tell_line(False, 0) == "<a href='tell'>Tell the others</a> &nbsp;\u00b7&nbsp; <a href='mark'>Mark this</a>"
    assert states.tell_line(False, 2) == "<a href='tell'>Tell the others</a> &nbsp;\u00b7&nbsp; <a href='mark'>Mark this</a> (2)"
    assert states.tell_line(True, 1) == "Copied. Paste it in the meeting chat (Ctrl+V). &nbsp;\u00b7&nbsp; <a href='mark'>Mark this</a> (1)"


def test_marks_are_kept_beside_the_recording_and_follow_a_rename(tmp_path):
    wav = tmp_path / "2026-12-03 182600 - Recording - 3EB1B383.wav"
    wav.write_bytes(b"x")
    assert marks.read(wav) == []
    marks.write(wav, [238.5, 61.0])
    assert marks.read(wav) == [61.0, 238.5]
    new = naming.rename_recording(wav, "Budget")
    assert marks.read(new) == [61.0, 238.5] and not marks.path(wav).exists()


def test_the_transcript_shows_each_mark_where_it_was_made_and_plays_from_it():
    from PySide6.QtWidgets import QApplication, QLabel
    from localrecorder.windows import TranscriptWindow

    class Player:
        duration, position, playing, error = 20.0, 0.0, False, ""
        played = []

        def pause(self):
            pass

        def play(self, seconds=None):
            self.played.append(seconds)
    QApplication.instance() or QApplication([])
    segs = transcript.parse_rows(["0.0\t2.0\tMe\tHello there.", "5.0\t8.0\tOthers\tClaude is crazy expensive.",
                                  "12.0\t14.0\tMe\tRight."])
    p = Player()
    none = lambda: None
    w = TranscriptWindow("Weekly", segs, p, lambda: True, none, none, none, none, marks=[4.5])
    texts = [l.text() for l in w.scroll.widget().findChildren(QLabel)]
    star = texts.index("\u2605 Marked")
    assert texts.index("Hello there.") < star < texts.index("Claude is crazy expensive.")
    w.next_mark()
    assert p.played == [4.5]
    w.close()


def test_no_marks_no_mark_row():
    from PySide6.QtWidgets import QApplication, QLabel
    from localrecorder.windows import TranscriptWindow

    class Player:
        duration, position, playing, error = 20.0, 0.0, False, ""

        def pause(self):
            pass
    QApplication.instance() or QApplication([])
    segs = transcript.parse_rows(["0.0\t2.0\tMe\tHello there."])
    none = lambda: None
    w = TranscriptWindow("Weekly", segs, Player(), lambda: True, none, none, none, none)
    assert not any("Mark" in l.text() for l in w.findChildren(QLabel) if l.isVisibleTo(w))
    w.close()


def test_on_kde_ctrl_alt_m_runs_localrecorder_mark(tmp_path, monkeypatch):
    import subprocess
    from localrecorder import shortcut
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(shortcut.sys, "platform", "linux")
    calls = []

    def gdbus(method, *args):
        calls.append((method, args))
        out = "([%d],)" % shortcut.key_code("Ctrl+Alt+M") if method == "setShortcut" else ""
        return subprocess.CompletedProcess([], 0, out, "")
    monkeypatch.setattr(shortcut, "_gdbus", gdbus)
    ok, _ = shortcut.register_mark()
    assert ok
    f = tmp_path / "applications" / "localrecorder-mark.desktop"
    assert "localrecorder mark" in f.read_text().replace("-m localrecorder mark", "localrecorder mark")
    assert any(m == "setShortcut" and "[%d]" % shortcut.key_code("Ctrl+Alt+M") in a for m, a in calls)
