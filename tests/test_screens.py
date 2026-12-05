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
    """Every word on screen: labels, buttons, and the transcript's lines."""
    from PySide6.QtWidgets import QAbstractButton, QLabel
    from localrecorder.windows import _Text
    texts = [w.text() for w in widget.findChildren(QLabel) + widget.findChildren(QAbstractButton) if w.isVisibleTo(widget)]
    return texts + [t for w in widget.findChildren(_Text) if w.isVisibleTo(widget) for t in w.texts()]


def test_recording_window_offers_no_transcribe_again():
    from localrecorder.windows import Notice
    _app()
    w = Notice()
    w.show_view("Transcription failed", "Recording", "Thursday", True, "Try again")
    assert not any("Transcribe again" in t for t in _texts(w))


class _Silent:
    duration, position, playing, error = 10.0, 0.0, False, ""

    def __init__(self):
        self.played = []

    def pause(self):
        pass

    def seek(self, seconds):
        self.position = seconds

    def play(self, seconds=None):
        self.played.append(seconds)


def _transcript_window(**done):
    from localrecorder import transcript
    from localrecorder.windows import TranscriptWindow
    _app()
    segs = transcript.parse_rows(["0.0	2.0	Me	Hello there."])
    calls = {k: (lambda k=k: done.setdefault("clicked", []).append(k)) for k in ("open_text", "transcribe_again", "rename", "show_folder")}
    w = TranscriptWindow("Weekly · Wed 3 Dec, 18:26", segs, _Silent(), lambda: True, **calls)
    w.resize(1120, 750)
    return w, done


def _click(widget, href):
    from PySide6.QtWidgets import QLabel
    label, = [l for l in widget.findChildren(QLabel) if "href='%s'" % href in l.text()]
    label.linkActivated.emit(href)


def _more(w):
    """The window's \u22ef menu: what is done less often."""
    from PySide6.QtWidgets import QToolButton
    button, = [b for b in w.findChildren(QToolButton) if b.text() == "\u22ef"]
    return button.menu()


def test_the_more_menu_has_show_in_folder_show_text_file_and_transcribe_again():
    w, done = _transcript_window()
    menu = _more(w)
    assert [a.text() for a in menu.actions()] == ["Show in folder", "Show text file", "Transcribe again", "Summarize again"]
    for a in menu.actions()[:3]:
        a.trigger()
    assert done["clicked"] == ["show_folder", "open_text", "transcribe_again"]
    assert not any("Transcribe again" in t or "Show in folder" in t for t in _texts(w))
    w.close()


def test_transcript_window_offers_rename_beside_the_name():
    w, done = _transcript_window()
    assert any("Weekly · Wed 3 Dec, 18:26" in t and "Rename" in t for t in _texts(w))
    _click(w, "rename")
    assert done["clicked"] == ["rename"]
    w.close()


def test_a_new_name_shows_in_the_open_transcript_window():
    w, _ = _transcript_window()
    w.set_title("Budget · Wed 3 Dec, 18:26")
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
    monkeypatch.setattr(shortcut, "changeable", lambda: kw.get("changeable", True))
    _app()
    s = Settings.load()
    s.only_me = kw.get("only_me", False)
    return SettingsDialog(s, keys_work=kw.get("keys_work", True))


def test_settings_opens_the_recordings_folder(monkeypatch):
    from PySide6.QtWidgets import QPushButton
    d = _settings(monkeypatch)
    opened = []
    d.open_folder.connect(opened.append)
    d.folder.setText("C:/Calls")
    [b for b in d.findChildren(QPushButton) if b.text() == "Open"][0].click()
    assert opened == ["C:/Calls"]
    d.reject()


def _menu_of(tmp_path, state="Idle"):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QMenu
    from localrecorder.app import App
    _app()
    told = []
    fake = SimpleNamespace(menu=QMenu(), s=SimpleNamespace(folder=str(tmp_path)), state=state, tx_state="",
                           tx_step=0, tx_percent=0, toggle=lambda: None, open_search=lambda: None,
                           settings=lambda: None, help=lambda: None, quit=lambda: None, uninstall=lambda: None,
                           rename=lambda wav: None, tell_others=lambda: told.append(1))
    App.build_menu(fake)
    return fake.menu, told


def test_the_recordings_menu_lists_recordings_only(tmp_path):
    menu, _ = _menu_of(tmp_path)
    rec, = [a.menu() for a in menu.actions() if a.text() == "Recordings"]
    assert not any("folder" in a.text().lower() for a in rec.actions())


def test_the_menu_offers_copy_notice_while_recording_and_before(tmp_path):
    for state in ("Idle", "Recording"):
        menu, told = _menu_of(tmp_path, state)
        copy, = [a for a in menu.actions() if a.text() == "Copy notice"]
        copy.trigger()
        assert told == [1]


def test_welcome_says_first_that_nothing_leaves_this_pc_and_the_summary_before_the_transcript():
    from localrecorder.windows import Welcome
    _app()
    first = _texts(Welcome("Ctrl+Alt+R"))[0]
    assert first.index("this PC") < first.index("summary") < first.index("to-dos")
    assert "transcript" not in first or first.index("to-dos") < first.index("transcript")


def test_settings_offers_change_only_where_the_keys_can_be_changed(monkeypatch):
    from PySide6.QtWidgets import QPushButton
    d = _settings(monkeypatch, changeable=False)       # Windows: Ctrl+Alt+R, fixed for now
    assert "Ctrl+Alt+R" in _texts(d)
    assert "Change..." not in [b.text() for b in d.findChildren(QPushButton)]
    d.reject()


def test_settings_leaves_out_a_shortcut_another_app_holds(monkeypatch):
    d = _settings(monkeypatch, keys_work=False)       # Windows refused Ctrl+Alt+R: taken
    assert not any("Shortcut" in t for t in _texts(d))
    d.reject()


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


def _button(w, text):
    from PySide6.QtWidgets import QAbstractButton
    found, = [b for b in w.findChildren(QAbstractButton) if b.text() == text and b.isVisibleTo(w)]
    return found


def test_copy_transcript_puts_the_whole_transcript_on_the_clipboard():
    from PySide6.QtGui import QGuiApplication
    w, _ = _transcript_window()
    b = _button(w, "Copy transcript")
    b.click()
    assert QGuiApplication.clipboard().text() == "Weekly \u00b7 Wed 3 Dec, 18:26\n\n[00:00:00] Me: Hello there.\n"
    assert b.text() == "Copied"
    w.close()


def _panel(**kw):
    from PySide6.QtWidgets import QMenu
    from localrecorder.windows import Panel
    _app()
    menu = QMenu()
    menu.addAction("Search...")
    return Panel(menu=menu, **kw), menu


def test_the_panels_more_button_holds_the_menu_with_or_without_a_tray():
    for in_taskbar in (False, True):
        p, menu = _panel(in_taskbar=in_taskbar)
        assert _button(p, "\u22ef").menu() is menu


def test_without_a_tray_closing_the_panel_only_minimises():
    app = _app()
    p, _ = _panel(in_taskbar=True)
    p.show_at(100, 100)
    p.close()
    app.processEvents()
    assert p.isMinimized() and p.isVisible()


def _show(p, v):
    p.show_lines(v)
    return [t for t in _texts(p) if t]


def test_the_panel_offers_record_when_not_recording():
    from localrecorder import states
    p, _ = _panel()
    texts = _show(p, states.panel_lines("Ready"))
    assert "Not recording" in texts and "Record" in texts
    assert not any(t in texts for t in ("Stop", "Bookmark"))


def test_the_panel_while_recording_has_meters_bookmark_and_stop():
    from localrecorder import states
    p, _ = _panel()
    p.set_recording(True)
    p.close_banner()
    texts = _show(p, states.recording_lines("00:23:41", ""))
    assert [t for t in texts if t] == ["00:23:41", "Others", "Me", "Bookmark", "Stop", "⋯"]
    p.set_marks(1)
    assert "Bookmark \u00b7 1" in _texts(p)


def test_started_for_a_call_the_status_line_takes_the_meters_place_and_discard_bookmarks():
    from localrecorder import states
    p, _ = _panel()
    p.set_recording(True)
    texts = _show(p, states.recording_lines("00:00:12", "Started", app="Teams"))
    assert "Started for the call in Teams" in texts and "Discard" in texts
    assert "Others" not in texts and not any(t.startswith("Bookmark") for t in texts)


def test_every_recording_starts_with_a_banner_to_tell_the_others():
    from localrecorder import states
    p, _ = _panel()
    assert states.ANNOUNCE_BANNER not in _show(p, states.panel_lines("Ready"))
    p.set_recording(True)
    texts = _show(p, states.recording_lines("00:00:05", ""))
    assert states.ANNOUNCE_BANNER in texts and "Copy notice" in texts and "×" in texts
    assert "Not now" not in texts and "Announce recording" not in texts


def test_copy_notice_copies_and_closes_the_banner():
    from localrecorder import states
    p, _ = _panel()
    p.set_recording(True)
    _show(p, states.recording_lines("00:00:05", ""))
    told = []
    p.tell.connect(lambda: told.append(1))
    _button(p, "Copy notice").click()
    assert told == [1] and states.ANNOUNCE_BANNER not in _texts(p)


def test_the_x_closes_the_banner_and_the_next_recording_asks_again():
    from localrecorder import states
    p, _ = _panel()
    p.set_recording(True)
    _show(p, states.recording_lines("00:00:05", ""))
    _button(p, "×").click()
    assert states.ANNOUNCE_BANNER not in _texts(p)
    p.set_recording(False)
    p.set_recording(True)
    assert states.ANNOUNCE_BANNER in _texts(p)


def test_settings_changes_the_announcement_in_each_language(monkeypatch):
    from localrecorder import announce
    announce.heard("sv")
    d = _settings(monkeypatch)
    assert "Announcement" in _texts(d)
    assert d.note.toPlainText() == announce.note("en")
    d.note.setPlainText("I record this call.")
    d.note_lang.setCurrentIndex(d.note_lang.findData("sv"))
    d.note.setPlainText("Jag spelar in.")
    d.values()
    assert announce.note("en") == "I record this call." and announce.note("sv") == "Jag spelar in."
    d.reject()


def test_write_it_with_local_ai_is_offered_for_other_languages_than_english(monkeypatch):
    from localrecorder import announce, notes
    monkeypatch.setattr(notes, "LLAMA_ASSET", ("x.zip", "0"))
    announce.heard("fr")
    d = _settings(monkeypatch)
    write = [b for b in d.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton)
             if b.text() == "Write it with local AI"][0]
    assert not write.isVisibleTo(d)
    d.note_lang.setCurrentIndex(d.note_lang.findData("fr"))
    assert write.isVisibleTo(d)
    asked = []
    d.write_note.connect(asked.append)
    write.click()
    assert asked == ["fr"]
    d.set_note("fr", "J'enregistre.")
    assert d.note.toPlainText() == "J'enregistre."
    d.reject()


def test_a_language_with_a_notice_built_in_offers_reset_not_local_ai(monkeypatch):
    from localrecorder import announce, notes
    monkeypatch.setattr(notes, "LLAMA_ASSET", ("x.zip", "0"))
    announce.heard("sv")
    d = _settings(monkeypatch)
    d.note_lang.setCurrentIndex(d.note_lang.findData("sv"))
    assert d.note.toPlainText() == announce.builtin("sv")
    assert "Write it with local AI" not in _texts(d) and "Reset to default" in _texts(d)
    d.reject()


def test_the_shortcuts_are_tooltips_on_their_buttons():
    from localrecorder import states
    p, _ = _panel()
    p.set_keys("Ctrl+Alt+R", "Ctrl+Alt+M")
    assert _button(p, "Record").toolTip() == "Ctrl+Alt+R"
    p.set_recording(True)
    _show(p, states.recording_lines("00:01:00", ""))
    assert _button(p, "Stop").toolTip() == "Ctrl+Alt+R"
    assert _button(p, "Bookmark").toolTip() == "Ctrl+Alt+M"
    p.set_keys("", "")
    assert _button(p, "Stop").toolTip() == ""


def test_without_a_tray_the_panel_still_stays_in_view_while_recording():
    from PySide6.QtWidgets import QMenu
    from localrecorder.windows import Panel
    app = _app()
    p = Panel(menu=QMenu(), in_taskbar=True)
    p.can_close = lambda: False      # recording
    p.show_at(100, 100)
    p.close()
    app.processEvents()
    assert p.isVisible() and not p.isMinimized()


def test_without_a_tray_minimising_while_recording_brings_the_panel_back():
    from PySide6.QtWidgets import QMenu
    from localrecorder.windows import Panel
    app = _app()
    p = Panel(menu=QMenu(), in_taskbar=True)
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
                         save_notes=lambda n: saved.append(json.dumps(n)), write_notes=lambda: wrote.append(1), **kw)
    w.resize(1120, 750)
    return w, saved, wrote


def _on_screen(w, widget):
    from PySide6.QtCore import QPoint
    return widget.mapTo(w, QPoint(0, 0))


def test_notes_and_transcript_are_side_by_side_on_a_wide_window():
    w, _, _ = _notes_window(NOTES)
    w.show()
    _app().processEvents()
    texts = _texts(w)
    assert any("The cloud bill went up again." in t for t in texts)
    assert any("To do · 1 of 1 left" in t for t in texts)
    assert any("send a breakdown by Friday" in t for t in texts)
    assert any("Great." in t for t in texts)
    assert _on_screen(w, w.notes_scroll).x() < _on_screen(w, w.scroll).x()
    assert not hasattr(w, "tabs")
    w.close()


def test_on_a_narrow_window_the_notes_go_on_top_of_the_transcript():
    w, _, _ = _notes_window(NOTES)
    w.resize(600, 1000)
    w.show()
    _app().processEvents()
    assert _on_screen(w, w.notes_scroll).y() < _on_screen(w, w.scroll).y()
    assert _button(w, "Copy as email").isVisibleTo(w) and _button(w, "Copy transcript").isVisibleTo(w)
    w.close()


def test_copy_notes_sits_above_the_notes_and_copy_transcript_above_the_transcript():
    w, _, _ = _notes_window(NOTES)
    w.show()
    _app().processEvents()
    notes, text = _on_screen(w, w.notes_scroll), _on_screen(w, w.scroll)
    cn, ct = _on_screen(w, w.copy_notes_button), _on_screen(w, _button(w, "Copy transcript"))
    assert cn.y() < notes.y() + 20 and abs(cn.x() - notes.x()) < w.width() / 2 - 50
    assert ct.y() < text.y() and ct.x() > notes.x() + w.notes_scroll.width() - 10
    w.close()


def test_a_todos_time_shows_its_line_in_the_transcript_and_plays_it():
    w, _, _ = _notes_window(NOTES)
    _click(w.notes_scroll, "at:0.0")
    assert w.player.played == [0.0]
    w.close()


def test_ticking_a_todo_is_saved():
    from PySide6.QtWidgets import QCheckBox
    w, saved, _ = _notes_window(NOTES)
    box, = w.notes_scroll.findChildren(QCheckBox)
    box.setChecked(True)
    assert json.loads(saved[-1])["todos"][0]["done"] is True
    assert any("To do · all done" in t for t in _texts(w.notes_scroll))
    w.close()


def test_the_notes_show_progress_until_the_notes_arrive():
    w, _, _ = _notes_window(None, "busy")
    w.show_notes_status("busy", 4, 13)
    assert any("Writing the summary: part 4 of 13" in t for t in _texts(w.notes_scroll))
    w.set_notes(NOTES)
    assert any("The cloud bill went up again." in t for t in _texts(w.notes_scroll))
    w.close()


def test_every_window_is_titled_local_recorder(monkeypatch):
    from PySide6.QtWidgets import QMenu
    from localrecorder.windows import Notice, Panel, SearchWindow, Welcome
    w, _, _ = _notes_window(NOTES)
    windows = [w, Panel(menu=QMenu()), Notice(), Welcome("Ctrl+Alt+R"), SearchWindow("."), _settings(monkeypatch)]
    assert [x.windowTitle() for x in windows] == ["Local Recorder"] * len(windows)
    for x in windows:
        x.close()


def test_copy_notes_is_a_button_that_copies_an_email_first():
    from PySide6.QtGui import QGuiApplication
    w, _, _ = _notes_window(NOTES)
    w.copy_notes_button.click()
    assert QGuiApplication.clipboard().text().startswith("Here are the notes from the meeting Weekly")
    assert w.copy_notes_button.text() == "Copied"
    w.close()


def test_copy_notes_arrow_picks_another_format_and_remembers_it():
    from PySide6.QtGui import QGuiApplication
    chosen = []
    w, _, _ = _notes_window(NOTES, save_format=chosen.append)
    menu = w.copy_notes_button.menu()
    assert [a.text() for a in menu.actions()] == ["Email", "GroupToDo", "Logseq", "Obsidian"]
    [a for a in menu.actions() if a.text() == "Obsidian"][0].trigger()
    assert QGuiApplication.clipboard().text().startswith("## Weekly")
    assert chosen == ["Obsidian"]
    from PySide6.QtTest import QTest
    QTest.qWait(2600)
    assert w.copy_notes_button.text() == "Copy for Obsidian"
    w.close()
    w, _, _ = _notes_window(NOTES, notes_format="Obsidian")
    w.copy_notes_button.click()
    assert QGuiApplication.clipboard().text().startswith("## Weekly")
    w.close()


def test_copy_notes_says_the_format_it_copies():
    for fmt, label in (("Email", "Copy as email"), ("GroupToDo", "Copy for GroupToDo"),
                       ("Logseq", "Copy for Logseq"), ("Obsidian", "Copy for Obsidian")):
        w, _, _ = _notes_window(NOTES, notes_format=fmt)
        assert w.copy_notes_button.text() == label
        w.close()


def test_a_format_picked_in_another_transcript_shows_here_too():
    w, _, _ = _notes_window(NOTES)
    w.set_notes_format("Logseq")
    assert w.copy_notes_button.text() == "Copy for Logseq"
    assert [a.text() for a in w.copy_notes_button.menu().actions() if a.isChecked()] == ["Logseq"]
    w.close()


def test_a_transcript_without_a_summary_offers_to_write_one():
    w, _, wrote = _notes_window(None, "")
    assert any("No summary yet." in t for t in _texts(w.notes_scroll))
    _click(w.notes_scroll, "write")
    assert wrote == [1]
    w.close()


def test_summarize_again_asks_first_then_writes_new_notes(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    w, _, wrote = _notes_window(NOTES)
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[1:3]) or QMessageBox.StandardButton.No)
    [a for a in _more(w).actions() if a.text() == "Summarize again"][0].trigger()
    assert asked and wrote == []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    [a for a in _more(w).actions() if a.text() == "Summarize again"][0].trigger()
    assert wrote == [1]
    assert any("The summary is written after the transcript" in t for t in _texts(w.notes_scroll))
    w.close()


def test_bookmarks_sit_in_the_notes_after_to_do_and_before_topics():
    w, _, _ = _notes_window(NOTES, marks=[3.5])
    texts = _texts(w.notes_scroll)
    heading = texts.index("Bookmarks")
    assert any("To do" in t for t in texts[:heading])
    assert texts.index("Topics") > heading
    assert any("00:03" in t and "Great." in t for t in texts[heading:texts.index("Topics")])
    _click(w.notes_scroll, "mark:0")
    assert w.player.played == [3.0]
    w.close()


def test_no_bookmarks_no_bookmarks_heading():
    w, _, _ = _notes_window(NOTES)
    assert "Bookmarks" not in _texts(w.notes_scroll)
    w.close()


def test_with_a_tray_the_panel_has_no_close_button_but_hide():
    from PySide6.QtCore import Qt
    app = _app()
    p, _ = _panel()
    hidden = []
    p.closed.connect(lambda: hidden.append(1))
    assert p.windowFlags() & Qt.WindowType.FramelessWindowHint
    hide = p.hide_button
    assert "tray" in hide.toolTip()
    p.show_at(100, 100)
    hide.click()
    app.processEvents()
    assert not p.isVisible() and hidden == [1]
    p.set_recording(True)
    p.show_lines(__import__("localrecorder.states", fromlist=["x"]).recording_lines("00:00:05", ""))
    assert not hide.isVisibleTo(p)   # never hidden while recording


def test_hidden_says_where_the_app_went():
    from localrecorder.windows import Hidden
    _app()
    h = Hidden()
    h.show_near_tray()
    assert any("tray" in t for t in _texts(h))
    h.close()
