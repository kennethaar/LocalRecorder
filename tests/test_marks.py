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


ROWS = ["0.0	2.0	Me	Hello there.", "5.0	8.0	Others	Claude is crazy expensive.",
        "7.0	7.5	Me	Yeah.", "12.0	14.0	Me	Right.", "40.0	42.0	Others	Later."]


def test_a_mark_moves_back_to_the_start_of_the_line_being_said():
    segs = transcript.parse_rows(ROWS)
    assert marks.place(6.5, segs) == 5.0     # while it was being said
    assert marks.place(20.0, segs) == 12.0   # 6 s after it ended: pressed late
    assert marks.place(7.2, segs) == 7.0     # the latest line on either side
    assert marks.place(13.0, segs) == 12.0
    assert marks.place(30.0, segs) == 30.0   # 16 s after the last line: where it was pressed


def test_the_mark_tip_says_where_it_is_and_why_it_moved():
    assert states.mark_tip("00:05", "Others", "Claude is crazy expensive.", "") ==         "★ 00:05 &nbsp;<b>Others:</b> Claude is crazy expensive."
    assert states.mark_tip("00:05", "Others", "one two three four five six seven eight nine ten eleven", "00:09") ==         ("★ 00:05 &nbsp;<b>Others:</b> one two three four five six seven eight nine ten…"
         "<br>Pressed at 00:09; moved back to where this line starts. Drag to change.")


class Player:
    duration, position, playing, error = 60.0, 0.0, False, ""

    def __init__(self):
        self.played = []

    def pause(self):
        pass

    def seek(self, seconds):
        self.position = seconds

    def play(self, seconds=None):
        self.played.append(seconds)


def _window(tmp_path, pressed):
    from PySide6.QtWidgets import QApplication
    from localrecorder.windows import TranscriptWindow
    app = QApplication.instance() or QApplication([])
    wav = tmp_path / "2026-12-03 182600 - Recording - 3EB1B383.wav"
    wav.write_bytes(b"x")
    marks.write(wav, pressed)
    p, none = Player(), lambda: None
    w = TranscriptWindow("Weekly", transcript.parse_rows(ROWS), p, lambda: True, none, none, none, none,
                         marks=marks.read(wav), save_marks=lambda ts: marks.write(wav, ts))
    w.show()
    app.processEvents()
    return w, p, wav


def _texts(w):
    from PySide6.QtWidgets import QLabel
    return [l.text() for l in w.scroll.widget().findChildren(QLabel)]


def _mouse(widget, kind, x, y, buttons):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    kinds = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove, "release": QEvent.Type.MouseButtonRelease}
    pos = QPointF(x, y)
    QApplication.sendEvent(widget, QMouseEvent(kinds[kind], pos, widget.mapToGlobal(pos), Qt.MouseButton.NoButton
                                               if kind == "move" else Qt.MouseButton.LeftButton, buttons,
                                               Qt.KeyboardModifier.NoModifier))


def test_the_transcript_shows_each_mark_at_the_start_of_its_line(tmp_path):
    w, _, _ = _window(tmp_path, [6.5])
    texts = _texts(w)
    star = texts.index("★ Marked")
    assert texts.index("Hello there.") < star < texts.index("Claude is crazy expensive.")
    assert "Pressed at 00:06" in w.markbar.tip(0)
    w.close()


def test_clicking_a_mark_over_the_timeline_plays_from_it(tmp_path):
    from PySide6.QtCore import Qt
    w, p, _ = _window(tmp_path, [6.5])
    x = w.markbar.x_of(5.0)
    _mouse(w.markbar, "press", x, 8, Qt.MouseButton.LeftButton)
    _mouse(w.markbar, "release", x, 8, Qt.MouseButton.NoButton)
    assert p.played == [5.0]
    w.close()


def test_dragging_a_mark_moves_it_a_second_a_pixel_to_the_nearest_line_and_keeps_it(tmp_path):
    from PySide6.QtCore import Qt
    w, _, wav = _window(tmp_path, [6.5])
    x = w.markbar.x_of(5.0)
    _mouse(w.markbar, "press", x, 8, Qt.MouseButton.LeftButton)
    _mouse(w.markbar, "move", x + 4, 8, Qt.MouseButton.LeftButton)
    assert w.lens.isVisible()
    _mouse(w.markbar, "move", x + 6, 8, Qt.MouseButton.LeftButton)   # 5 s + 6 s: nearest line starts at 12 s
    _mouse(w.markbar, "release", x + 6, 8, Qt.MouseButton.NoButton)
    assert not w.lens.isVisible()
    assert marks.read(wav) == [12.0]
    texts = _texts(w)
    assert texts.index("Yeah.") < texts.index("★ Marked") < texts.index("Right.")
    assert "Pressed at" not in w.markbar.tip(0)
    w.close()


def test_arrow_keys_move_a_chosen_mark_one_line(tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    w, _, wav = _window(tmp_path, [6.5])
    x = w.markbar.x_of(5.0)
    _mouse(w.markbar, "press", x, 8, Qt.MouseButton.LeftButton)
    _mouse(w.markbar, "release", x, 8, Qt.MouseButton.NoButton)
    QTest.keyClick(w.markbar, Qt.Key.Key_Right)
    assert marks.read(wav) == [7.0]
    QTest.keyClick(w.markbar, Qt.Key.Key_Left)
    QTest.keyClick(w.markbar, Qt.Key.Key_Left)
    assert marks.read(wav) == [0.0]
    w.close()


def test_a_tick_beside_the_scrollbar_plays_from_the_mark(tmp_path):
    from PySide6.QtCore import Qt
    w, p, _ = _window(tmp_path, [13.0])
    y = w.rail.y_of(0)
    _mouse(w.rail, "press", 6, y, Qt.MouseButton.LeftButton)
    _mouse(w.rail, "release", 6, y, Qt.MouseButton.NoButton)
    assert p.played == [12.0]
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
    assert not w.markbar.isVisibleTo(w) and not w.rail.isVisibleTo(w)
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
