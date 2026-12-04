"""Where the floating windows appear."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _inside(win):
    from PySide6.QtGui import QGuiApplication
    screen = QGuiApplication.primaryScreen().availableGeometry()
    return screen.contains(win.frameGeometry())


def test_recording_window_is_kept_on_screen_where_the_panel_was():
    """The panel sits near the bottom corner; the taller recording window opens at its place
    and must still show its button."""
    from PySide6.QtGui import QGuiApplication
    from localrecorder.windows import Notice
    app = _app()
    screen = QGuiApplication.primaryScreen().availableGeometry()
    w = Notice()
    w.show_view("Transcription failed", "Recording", "Thursday", True, "Try again")
    w.show_at(screen.right() - 50, screen.bottom() - 50)
    app.processEvents()
    assert _inside(w)


def test_recording_window_stays_on_screen_when_it_grows():
    from PySide6.QtGui import QGuiApplication
    from localrecorder.windows import Notice
    app = _app()
    screen = QGuiApplication.primaryScreen().availableGeometry()
    w = Notice()
    w.show_view("Transcribing", "Recording", "", True, "Cancel")
    w.show_at(screen.left() + 10, screen.bottom() - w.height() - 10)
    app.processEvents()
    w.show_view("Transcription failed", "Recording", "Thursday\nThe file was incomplete.", True,
                "Try again", "A longer line\nover\nseveral\nrows", 50)
    app.processEvents()
    assert _inside(w)


def _texts(widget):
    from PySide6.QtWidgets import QAbstractButton, QLabel
    return [w.text() for w in widget.findChildren(QLabel) + widget.findChildren(QAbstractButton) if w.isVisibleTo(widget)]


def test_recording_window_offers_no_transcribe_again():
    from localrecorder.windows import Notice
    _app()
    w = Notice()
    w.show_view("Transcription failed", "Recording", "Thursday", True, "Try again")
    assert not any("Transcribe again" in t for t in _texts(w))


class _Silent:
    duration, position, playing, error = 10.0, 0.0, False, ""

    def pause(self):
        pass


def _transcript_window(**done):
    from localrecorder import transcript
    from localrecorder.windows import TranscriptWindow
    _app()
    segs = transcript.parse_rows(["0.0	2.0	Me	Hello there."])
    calls = {k: (lambda k=k: done.setdefault("clicked", []).append(k)) for k in ("open_text", "transcribe_again", "rename", "show_folder")}
    w = TranscriptWindow("Weekly · Wed 3 Dec, 18:26", segs, _Silent(), lambda: True, **calls)
    return w, done


def _click(widget, href):
    from PySide6.QtWidgets import QLabel
    label, = [l for l in widget.findChildren(QLabel) if "href='%s'" % href in l.text()]
    label.linkActivated.emit(href)


def test_transcript_window_offers_transcribe_again():
    w, _ = _transcript_window()
    assert any("Transcribe again" in t for t in _texts(w))
    w.close()


def test_transcript_window_offers_rename_beside_the_name():
    w, done = _transcript_window()
    assert any("Weekly · Wed 3 Dec, 18:26" in t and "Rename" in t for t in _texts(w))
    _click(w, "rename")
    assert done["clicked"] == ["rename"]
    w.close()


def test_transcript_window_offers_show_in_folder():
    w, done = _transcript_window()
    assert any("Show in folder" in t for t in _texts(w))
    _click(w, "show")
    assert done["clicked"] == ["show_folder"]
    w.close()


def test_a_new_name_shows_in_the_open_transcript_window():
    w, _ = _transcript_window()
    w.set_title("Budget · Wed 3 Dec, 18:26")
    assert w.windowTitle() == "Budget · Wed 3 Dec, 18:26"
    assert any("Budget · Wed 3 Dec, 18:26" in t and "Rename" in t for t in _texts(w))
    w.close()


def _settings(monkeypatch, **kw):
    from localrecorder import devices, shortcut
    from localrecorder.settings import Settings
    from localrecorder.windows import SettingsDialog

    class NoMeter:
        def __init__(self, *a):
            pass

        def take(self):
            return 0

        def close(self):
            pass
    monkeypatch.setattr(devices, "speakers", lambda: [])
    monkeypatch.setattr(devices, "microphones", lambda: [])
    monkeypatch.setattr(devices, "Meter", NoMeter)
    monkeypatch.setattr(shortcut, "available", lambda: kw.get("shortcut", True))
    _app()
    s = Settings.load()
    s.only_me = kw.get("only_me", False)
    return SettingsDialog(s)


def test_settings_has_no_language_choice(monkeypatch):
    d = _settings(monkeypatch)
    assert not any("Meetings are mostly in" in t for t in _texts(d))
    d.reject()


def test_only_me_hides_the_others_device_instead_of_greying_it(monkeypatch):
    d = _settings(monkeypatch, only_me=True)
    assert not any(t.startswith("Others") for t in _texts(d))
    assert not d.speakers.isVisibleTo(d)
    d.record.setCurrentIndex(0)
    assert d.speakers.isVisibleTo(d) and any(t.startswith("Others") for t in _texts(d))
    d.reject()


def test_settings_offers_the_shortcut_only_where_it_works(monkeypatch):
    d = _settings(monkeypatch, shortcut=False)
    assert not any("Shortcut" in t for t in _texts(d))
    d.reject()
    d = _settings(monkeypatch, shortcut=True)
    assert any("Shortcut" in t for t in _texts(d))
    d.reject()


def test_copy_text_puts_the_whole_transcript_on_the_clipboard():
    from PySide6.QtGui import QGuiApplication
    w, _ = _transcript_window()
    w.tabs.setCurrentIndex(0)   # Copy text is on the Transcript tab
    _click(w, "copy")
    assert QGuiApplication.clipboard().text() == "Weekly \u00b7 Wed 3 Dec, 18:26\n\n[00:00:00] Me: Hello there.\n"
    assert any("Copied" in t for t in _texts(w))
    w.close()


def test_without_a_tray_the_panel_has_the_menu_and_closing_only_minimises():
    from PySide6.QtWidgets import QMenu, QToolButton
    from localrecorder.windows import Panel
    app = _app()
    menu = QMenu()
    menu.addAction("Search...")
    p = Panel(menu=menu)
    p.show_at(100, 100)
    button, = [b for b in p.findChildren(QToolButton) if b.text() == "\u2630"]
    assert button.menu() is menu
    p.close()
    app.processEvents()
    assert p.isMinimized() and p.isVisible()


def test_with_a_tray_the_panel_has_no_menu_button():
    from PySide6.QtWidgets import QToolButton
    from localrecorder.windows import Panel
    _app()
    p = Panel()
    assert not [b for b in p.findChildren(QToolButton) if b.text() == "\u2630"]


def test_without_a_tray_the_panel_still_stays_in_view_while_recording():
    from PySide6.QtWidgets import QMenu
    from localrecorder.windows import Panel
    app = _app()
    p = Panel(menu=QMenu())
    p.can_close = lambda: False      # recording
    p.show_at(100, 100)
    p.close()
    app.processEvents()
    assert p.isVisible() and not p.isMinimized()


def test_without_a_tray_minimising_while_recording_brings_the_panel_back():
    from PySide6.QtWidgets import QMenu
    from localrecorder.windows import Panel
    app = _app()
    p = Panel(menu=QMenu())
    p.can_close = lambda: False
    p.show_at(100, 100)
    p.showMinimized()
    for _ in range(3):
        app.processEvents()
    assert not p.isMinimized()


NOTES = {"summary": "The cloud bill went up again.", "topics": [{"at": 3.0, "title": "Budget"}],
         "todos": [{"at": 0.0, "who": "Me", "text": "send a breakdown by Friday", "done": False}],
         "waiting": []}


def _notes_window(notes=None, status="", **kw):
    from localrecorder import transcript
    from localrecorder.windows import TranscriptWindow
    _app()
    segs = transcript.parse_rows(["0.0	2.0	Me	I'll send a breakdown by Friday.", "3.0	4.0	Others	Great."])
    saved, wrote = [], []
    w = TranscriptWindow("Weekly · Wed 3 Dec, 18:26", segs, _Silent(), lambda: True, lambda: None, lambda: None,
                         lambda: None, lambda: None, notes=notes, notes_status=status,
                         save_notes=lambda n: saved.append(json.dumps(n)), write_notes=lambda: wrote.append(1))
    return w, saved, wrote


def test_transcript_window_opens_on_the_summary():
    w, _, _ = _notes_window(NOTES)
    assert w.tabs.tabText(w.tabs.currentIndex()) == "Summary"
    assert [w.tabs.tabText(i) for i in range(w.tabs.count())] == ["Transcript", "Summary"]
    texts = _texts(w.tabs.currentWidget())
    assert any("The cloud bill went up again." in t for t in texts)
    assert any("To do · 1 of 1 left" in t for t in texts)
    assert any("send a breakdown by Friday" in t for t in texts)
    w.close()


def test_a_todos_time_shows_its_line_in_the_transcript():
    w, _, _ = _notes_window(NOTES)
    _click(w.tabs.currentWidget(), "at:0.0")
    assert w.tabs.tabText(w.tabs.currentIndex()) == "Transcript"
    w.close()


def test_ticking_a_todo_is_saved():
    from PySide6.QtWidgets import QCheckBox
    w, saved, _ = _notes_window(NOTES)
    box, = w.tabs.currentWidget().findChildren(QCheckBox)
    box.setChecked(True)
    assert json.loads(saved[-1])["todos"][0]["done"] is True
    assert any("To do · all done" in t for t in _texts(w.tabs.currentWidget()))
    w.close()


def test_summary_tab_shows_progress_until_the_notes_arrive():
    w, _, _ = _notes_window(None, "busy")
    w.show_notes_status("busy", 4, 13)
    assert any("Writing the summary: part 4 of 13" in t for t in _texts(w.tabs.currentWidget()))
    w.set_notes(NOTES)
    assert any("The cloud bill went up again." in t for t in _texts(w.tabs.currentWidget()))
    w.close()


def test_a_transcript_without_a_summary_offers_to_write_one():
    w, _, wrote = _notes_window(None, "")
    assert any("No summary yet." in t for t in _texts(w.tabs.currentWidget()))
    _click(w.tabs.currentWidget(), "write")
    assert wrote == [1]
    w.close()
