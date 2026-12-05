"""After recording, in the transcript window: Bookmark the moment playing, and highlight lines
(select them, right-click, Highlight). The local AI names what each highlight is about."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from localrecorder import marks, naming, notes, transcript
from test_marks import ROWS, Player, _mouse


def _window(tmp_path, pressed=(), highlights=()):
    from PySide6.QtWidgets import QApplication
    from localrecorder.windows import TranscriptWindow
    app = QApplication.instance() or QApplication([])
    wav = tmp_path / "2026-12-03 182600 - Recording - 3EB1B383.wav"
    wav.write_bytes(b"x")
    marks.write(wav, list(pressed))
    if highlights:
        marks.write_highlights(wav, list(highlights))
    p, none, named = Player(), lambda: None, []
    w = TranscriptWindow("Weekly", transcript.parse_rows(ROWS), p, lambda: True, none, none, none, none,
                         marks=marks.read(wav), save_marks=lambda ts: marks.write(wav, ts),
                         highlights=marks.read_highlights(wav),
                         save_highlights=lambda items: marks.write_highlights(wav, items),
                         name_highlights=lambda: named.append(1))
    w.resize(1120, 750)
    w.show()
    app.processEvents()
    return w, p, wav, named


def _line_pos(w, text):
    """A point on the transcript line with these words, in the text's own coordinates."""
    from PySide6.QtCore import QPoint
    r = w.scroll.rect_of(w.scroll.texts().index(text))
    return r.center().toPoint() - QPoint(w.scroll.horizontalScrollBar().value(), w.scroll.verticalScrollBar().value())


def _select(w, first, last):
    """Selects the transcript from the line with `first` to the line with `last`, as a drag would."""
    from PySide6.QtGui import QTextCursor
    texts, doc = w.scroll.texts(), w.scroll.document()
    c = QTextCursor(doc.findBlockByNumber(texts.index(first)))
    end = doc.findBlockByNumber(texts.index(last))
    c.setPosition(end.position() + end.length() - 1, QTextCursor.MoveMode.KeepAnchor)
    w.scroll.setTextCursor(c)


def _choose(w, text, item):
    menu = w.scroll.menu_at(_line_pos(w, text))
    action, = [a for a in menu.actions() if a.text() == item]
    action.trigger()


def _notes_texts(w):
    from PySide6.QtWidgets import QLabel
    return [l.text() for l in w.notes_scroll.widget().findChildren(QLabel)]


def test_highlights_are_kept_beside_the_recording_and_follow_a_rename(tmp_path):
    wav = tmp_path / "2026-12-03 182600 - Recording - 3EB1B383.wav"
    wav.write_bytes(b"x")
    assert marks.read_highlights(wav) == []
    marks.write_highlights(wav, [{"from": 5.0, "to": 8.0, "title": ""}])
    marks.set_highlight_title(wav, 5.0, 8.0, "Cost of Claude")
    new = naming.rename_recording(wav, "Budget")
    assert marks.read_highlights(new) == [{"from": 5.0, "to": 8.0, "title": "Cost of Claude"}]


def test_the_bookmark_button_marks_the_line_playing(tmp_path):
    from PySide6.QtWidgets import QToolButton
    w, p, wav, _ = _window(tmp_path)
    p.position = 6.5
    button, = [b for b in w.findChildren(QToolButton) if b.text() == "Bookmark"]
    button.click()
    assert marks.read(wav) == [5.0]
    assert "Bookmark" in w.scroll.texts() and w.markbar.isVisible()
    w.close()


def test_selected_lines_become_a_highlight_that_the_ai_is_asked_to_name(tmp_path):
    w, _, wav, named = _window(tmp_path)
    _select(w, "Claude is crazy expensive.", "Yeah.")
    _choose(w, "Yeah.", "Highlight")
    assert marks.read_highlights(wav) == [{"from": 5.0, "to": 8.0, "title": ""}]
    assert named == [1]
    texts = _notes_texts(w)
    assert any("00:05" in t and "Naming..." in t for t in texts)
    assert w.markbar.isVisible()
    w.close()


def test_a_named_highlight_shows_its_name_in_the_notes_and_over_the_bar(tmp_path):
    w, p, _, _ = _window(tmp_path, highlights=[{"from": 5.0, "to": 8.0, "title": "Cost of Claude"}])
    assert any("Cost of Claude" in t for t in _notes_texts(w))
    assert "Cost of Claude" in w.markbar.highlight_tip(0)
    from test_screens import _click
    _click(w.notes_scroll, "hl:0")
    assert p.played == [5.0]
    w.close()


def test_the_name_arrives_while_the_window_is_open(tmp_path):
    w, _, _, _ = _window(tmp_path, highlights=[{"from": 5.0, "to": 8.0, "title": ""}])
    w.set_highlights([{"from": 5.0, "to": 8.0, "title": "Cost of Claude"}])
    assert any("Cost of Claude" in t for t in _notes_texts(w))
    w.close()


def test_remove_highlight_from_the_right_click_menu(tmp_path):
    w, _, wav, _ = _window(tmp_path, highlights=[{"from": 5.0, "to": 8.0, "title": "Cost"}])
    _choose(w, "Yeah.", "Remove highlight")
    assert marks.read_highlights(wav) == []
    w.close()


def test_remove_bookmark_from_the_right_click_menu(tmp_path):
    w, _, wav, _ = _window(tmp_path, pressed=[6.5])
    _choose(w, "Bookmark", "Remove bookmark")
    assert marks.read(wav) == []
    assert "Bookmark" not in w.scroll.texts()
    w.close()


def test_dragging_a_highlights_end_on_the_bar_moves_it_to_a_line_end(tmp_path):
    from PySide6.QtCore import Qt
    w, _, wav, _ = _window(tmp_path, highlights=[{"from": 5.0, "to": 8.0, "title": "Cost"}])
    bar, x = w.markbar, w.markbar.x_of(8.0)
    y = bar.height() - 3
    _mouse(bar, "press", x, y, Qt.MouseButton.LeftButton)
    _mouse(bar, "move", x + 4, y, Qt.MouseButton.LeftButton)
    _mouse(bar, "move", x + 6, y, Qt.MouseButton.LeftButton)    # 8 s + 6 s: the nearest line end is 14 s
    _mouse(bar, "release", x + 6, y, Qt.MouseButton.NoButton)
    assert marks.read_highlights(wav) == [{"from": 5.0, "to": 14.0, "title": "Cost"}]
    w.close()


def test_the_ai_names_each_highlight_without_a_name_from_its_lines():
    segs = transcript.parse_rows(ROWS)
    asked = []

    def ask(system, user, max_tokens, schema=None):
        asked.append(user)
        return '"Cost of Claude."\n'
    items = [{"from": 5.0, "to": 8.0, "title": ""}, {"from": 12.0, "to": 14.0, "title": "Kept"}]
    assert notes.name_highlights(segs, items, ask) == [(5.0, 8.0, "Cost of Claude")]
    assert len(asked) == 1 and "Claude is crazy expensive." in asked[0] and "Right." not in asked[0]


def test_the_helper_tells_the_app_each_new_name(tmp_path, monkeypatch, capsys):
    import json

    class Server:
        def __init__(self, exe, model):
            pass

        def ask(self, system, user, max_tokens, schema=None):
            return "Cost of Claude"

        def close(self):
            pass
    wav = tmp_path / "2026-12-03 182600 - Recording - 3EB1B383.wav"
    srt = wav.with_suffix(".srt")
    srt.write_text(transcript.subtitles(transcript.parse_rows(ROWS)), encoding="utf-8")
    marks.write_highlights(wav, [{"from": 5.0, "to": 8.0, "title": ""}])
    for name, value in (("get_llama", lambda: "llama"), ("get_model", lambda: "model"), ("Server", Server),
                        ("keep_awake", lambda: None)):
        monkeypatch.setattr(notes, name, value)
    assert notes.main(["--highlights", str(marks.highlights_path(wav)), str(srt)]) == 0
    said = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert {"state": "Highlight", "from": 5.0, "to": 8.0, "title": "Cost of Claude"} in said
    assert said[-1] == {"state": "Done"}
    assert marks.read_highlights(wav)[0]["title"] == ""   # the app writes it, not the helper
