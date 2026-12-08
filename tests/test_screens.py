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


def _every_place(w):
    """Where w is each time it shows, moves or changes size while shown."""
    from PySide6.QtCore import QEvent, QObject
    seen = []

    class Spy(QObject):
        def eventFilter(self, o, e):
            if e.type() in (QEvent.Type.Show, QEvent.Type.Move, QEvent.Type.Resize) and o.isVisible():
                seen.append(o.frameGeometry())
            return False

    w._spy = Spy()
    w.installEventFilter(w._spy)
    return seen


def test_recording_window_is_never_seen_off_screen_not_even_for_a_moment():
    """It opened where the panel was, below the screen's edge, then jumped up; and again when it
    grew from Recording saved to Transcribing (2026-12-05)."""
    from PySide6.QtGui import QGuiApplication
    from localrecorder.windows import Notice
    app = _app()
    screen = QGuiApplication.primaryScreen().availableGeometry()
    w = Notice()
    seen = _every_place(w)
    w.show_view("Recording saved", "Recording", "Saturday", True, "Transcribe")
    w.show_at(screen.right() - 300, screen.bottom() - 40)
    app.processEvents()
    w.show_view("Transcribing", "Recording", "Saturday", True, "Cancel", "A longer line\nover\nseveral\nrows", -1)
    app.processEvents()
    assert seen and all(screen.contains(f) for f in seen), [f.getRect() for f in seen]


def test_recording_window_can_be_minimised_and_has_no_show_in_folder():
    from PySide6.QtCore import Qt
    from localrecorder.windows import Notice
    _app()
    w = Notice()
    w.show_view("Transcribing", "Recording", "Saturday", True, "Cancel", "Getting ready...", -1)
    flags = w.windowFlags()
    assert flags & Qt.WindowType.WindowMinimizeButtonHint and not flags & Qt.WindowType.WindowMaximizeButtonHint
    assert (flags & Qt.WindowType.WindowType_Mask) == Qt.WindowType.Window   # in the taskbar, so it comes back
    assert not any("Show in folder" in t for t in _texts(w))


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
    return SettingsDialog(s, recording=kw.get("recording", False), keys_work=kw.get("keys_work", True))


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
                           tx_step=0, tx_percent=0, toggle=lambda: None,
                           settings=lambda: None, help=lambda: None, quit=lambda: None, open_recordings=lambda: None,
                           rename=lambda wav: None, tell_others=lambda: told.append(1))
    App.build_menu(fake)
    return fake.menu, told


def test_the_menu_opens_one_recordings_window_and_has_no_uninstall(tmp_path):
    """Search and the Recordings list are one window; Uninstall is in Settings (2026-12-05)."""
    menu, _ = _menu_of(tmp_path)
    texts = [a.text() for a in menu.actions()]
    assert "Recordings..." in texts
    assert not any(a.menu() for a in menu.actions())
    assert "Search..." not in texts and "Uninstall..." not in texts


def test_settings_ends_with_remove_the_app(monkeypatch):
    from PySide6.QtWidgets import QPushButton
    d = _settings(monkeypatch)
    asked = []
    d.uninstall.connect(lambda: asked.append(1))
    texts = _texts(d)
    assert texts.index("Remove the app") > texts.index("If something goes wrong")
    [b for b in d.findChildren(QPushButton) if b.text() == "Uninstall..."][0].click()
    assert asked == [1]
    d.reject()


def test_settings_offers_no_uninstall_while_recording(monkeypatch):
    d = _settings(monkeypatch, recording=True)
    assert "Uninstall..." not in _texts(d) and "Remove the app" not in _texts(d)
    d.reject()


def _recording(folder, stamp, name, text=""):
    wav = folder / ("%s - %s - 1234ABCD.wav" % (stamp, name))
    wav.write_bytes(b"")
    if text:
        srt = "1\n00:00:01,000 --> 00:00:03,000\nMe: %s\n" % text
        wav.with_suffix(".srt").write_text(srt, encoding="utf-8")
        wav.with_suffix(".txt").write_text(text, encoding="utf-8")
    return wav


def _settle(w):
    """The window reads the folder on a thread: lets the event loop hand the result back."""
    import time
    end = time.monotonic() + 5
    while w.busy and time.monotonic() < end:
        _app().processEvents()
        time.sleep(0.005)
    assert not w.busy


def test_the_recordings_window_lists_recordings_by_day_and_opens_one(tmp_path):
    import datetime
    from localrecorder.windows import RecordingsWindow
    _app()
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    new = _recording(tmp_path, today + " 140000", "Weekly sync")
    _recording(tmp_path, "2026-11-03 103000", "Kari one to one")
    w = RecordingsWindow(tmp_path)
    _settle(w)
    opened = []
    w.opened.connect(opened.append)
    texts = _texts(w)
    nov = [k for k, t in enumerate(texts) if t.startswith("Tuesday 3 November")]
    assert nov and texts.index("Today") < nov[0]
    assert any("Weekly sync" in t and "14:00" in t for t in texts)
    _click(w.scroll, "open:%s" % new)
    assert opened == [str(new)]
    w.close()


def test_typing_in_the_recordings_window_shows_the_lines_found(tmp_path):
    from localrecorder.windows import RecordingsWindow
    _app()
    _recording(tmp_path, "2026-11-03 103000", "Kari one to one", "The budget is late.")
    w = RecordingsWindow(tmp_path)
    w.box.setText("budget")
    w.search()
    _settle(w)
    texts = _texts(w)
    assert any("budget" in t for t in texts) and "Tuesday 3 November" not in texts
    w.close()


def test_the_menu_offers_copy_notice_while_recording_and_before(tmp_path):
    for state in ("Idle", "Recording"):
        menu, told = _menu_of(tmp_path, state)
        copy, = [a for a in menu.actions() if a.text() == "Copy notice"]
        copy.trigger()
        assert told == [1]


def test_welcome_starts_with_what_it_does_and_that_it_stays_on_this_pc():
    from localrecorder.windows import Welcome
    _app()
    texts = _texts(Welcome("Ctrl+Alt+R"))
    assert texts[0].startswith("Your calls, summarized and written down. On your PC only.")
    assert not any("Others are not told" in t for t in texts)
    assert not any("they agree" in t for t in texts)   # the panel asks; said once, there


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
    assert not any(t in texts for t in ("Stop", "Bookmark", "×", "Say you're recording"))


def test_the_panel_while_recording_has_meters_bookmark_and_stop():
    from localrecorder import states
    p, _ = _panel()
    p.set_recording(True)
    texts = _show(p, states.recording_lines("00:23:41", ""))
    assert [t for t in texts if t] == ["Local Recorder " + __import__("localrecorder").VERSION, "00:23:41", "Others", "Me", "Bookmark", "Stop", "⋯"]
    p.set_marks(1)
    assert "Bookmark \u00b7 1" in _texts(p)


def test_before_recording_the_panel_asks_once_with_copy_and_an_x():
    from localrecorder import states
    p, _ = _panel()
    p.set_note_tip("We record this call.")
    texts = _show(p, states.ask_lines("Teams"))
    assert "Call in Teams" in texts and "Say you're recording" in texts and "They agreed: Record" in texts and "×" in texts
    assert not any(t in texts for t in ("Others", "Me", "Stop", "Record")) and not any(t.startswith("Bookmark") for t in texts)
    copy = p.copy_button
    assert copy.isVisibleTo(p) and copy.toolTip() == "Copy the notice:\nWe record this call."
    copied, no = [], []
    p.copy.connect(lambda: copied.append(1))
    p.cancel.connect(lambda: no.append(1))
    copy.click()
    _button(p, "×").click()
    assert copied == [1] and no == [1]
    _show(p, states.panel_lines("Ready"))
    assert not copy.isVisibleTo(p)


def test_a_recording_has_no_banner_and_no_x():
    """They agreed before it started: nothing left to ask while it records."""
    from localrecorder import states
    p, _ = _panel()
    p.set_recording(True)
    texts = _show(p, states.recording_lines("00:00:05", ""))
    assert "×" not in texts and "Copy notice" not in texts and "Say you're recording" not in texts


def _asker():
    """The controller's ask-first steps, on a stand-in: what started and what was copied."""
    from types import SimpleNamespace
    from localrecorder.app import App
    started, copied = [], []
    f = SimpleNamespace(state="Ready", ask_app="", for_call=False)
    f.start = lambda title="": (started.append(title), setattr(f, "state", "Starting"))
    f.tell_others = lambda: copied.append(1)
    f.show_state = f.show_panel = f.stop = f.ready_capture = f.drop_ready_capture = f.keep_ready = lambda: None
    for name in ("toggle", "ask", "ask_next", "cancel_ask"):
        setattr(f, name, getattr(App, name).__get__(f))
    return f, started, copied


def test_record_asks_then_they_agreed_records():
    f, started, copied = _asker()
    f.toggle()                       # Record, or Ctrl+Alt+R: asks
    assert f.state == "Asking" and started == [] and copied == []
    f.toggle()                       # They agreed: Record
    assert started == [""] and f.state == "Starting"


def test_a_call_records_with_one_click():
    f, started, copied = _asker()
    f.ask("Teams")
    assert started == []
    f.ask_next()                     # They agreed: Record
    assert started == ["Call in Teams"] and f.for_call and copied == []


def test_the_x_records_nothing():
    f, started, _ = _asker()
    f.ask("Teams")
    f.cancel_ask()
    assert f.state == "Ready" and started == []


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
    _show(p, states.panel_lines("Ready"))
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


def test_every_window_is_titled_local_recorder_and_its_version(monkeypatch):
    from PySide6.QtWidgets import QMenu
    from localrecorder import VERSION
    from localrecorder.windows import Notice, Panel, RecordingsWindow, Welcome
    w, _, _ = _notes_window(NOTES)
    windows = [w, Panel(menu=QMenu()), Notice(), Welcome("Ctrl+Alt+R"), RecordingsWindow("."), _settings(monkeypatch)]
    assert [x.windowTitle() for x in windows] == ["Local Recorder " + VERSION] * len(windows)
    assert windows[1].title_label.text() == "Local Recorder " + VERSION   # the panel draws its own title line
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


def test_panel_without_title_bar_shows_the_app_name_above_with_hide_beside_it():
    """Frameless, it had no title (2026-12-05). Panel C: a title line, Hide on it."""
    from localrecorder.windows import TITLE as APP_NAME
    app = _app()
    p, _ = _panel()
    p.show_at(100, 100)
    app.processEvents()
    assert APP_NAME in _texts(p)
    title = next(w for w in p.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel)
                 if w.text() == APP_NAME)
    top = lambda w: w.mapTo(p, w.rect().topLeft()).y()
    mid = lambda w: w.mapTo(p, w.rect().center()).y()
    assert mid(title) < top(p.status)                        # above the row
    assert abs(mid(p.hide_button) - mid(title)) <= 4         # Hide on the same line
    p.close()


def test_panel_title_line_has_its_own_shade():
    from localrecorder.windows import TITLE as APP_NAME
    from PySide6.QtWidgets import QLabel
    app = _app()
    p, _ = _panel()
    p.show_at(100, 100)
    app.processEvents()
    img = p.grab().toImage()
    title = next(w for w in p.findChildren(QLabel) if w.text() == APP_NAME)
    y_title = title.mapTo(p, title.rect().center()).y()
    y_row = p.button.mapTo(p, p.button.rect().bottomLeft()).y() + 3
    assert img.pixelColor(p.width() - 60, y_title) != img.pixelColor(p.width() - 60, y_row)
    p.close()


def test_panel_stays_on_top_only_while_asking_or_recording():
    """Idle, other windows go over it (2026-12-05); asking and recording are always in view."""
    from PySide6.QtCore import Qt
    from localrecorder import states
    on_top = lambda p: bool(p.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
    p, _ = _panel()
    p.show_lines(states.panel_lines("Ready"))
    assert not on_top(p)
    p.show_lines(states.ask_lines("Teams"))
    assert on_top(p)
    p.show_lines(states.panel_lines("Ready"))
    assert not on_top(p)
    p.set_recording(True)
    p.show_lines(states.recording_lines("00:00:05", ""))
    assert on_top(p)


def test_hidden_says_where_the_app_went():
    from localrecorder.windows import Hidden
    _app()
    h = Hidden()
    h.show_near_tray()
    assert any("tray" in t for t in _texts(h))
    h.close()


def test_recording_window_opens_by_the_tray_wherever_the_panel_was():
    """It opened where the panel was, which may be the middle of the screen (2026-12-05)."""
    from PySide6.QtGui import QGuiApplication
    from localrecorder.windows import Notice
    app = _app()
    screen = QGuiApplication.primaryScreen().availableGeometry()
    w = Notice()
    w.show_view("Recording saved", "Recording", "Saturday", True, "Transcribe")
    w.show_near_tray()
    app.processEvents()
    f = w.frameGeometry()
    assert _inside(w)
    assert screen.right() - f.right() < 40 and screen.bottom() - f.bottom() < 40, f.getRect()


def test_panel_opens_by_the_tray_wherever_it_was_left():
    """It opened where it was last dragged, the middle of the screen (2026-12-05)."""
    from types import SimpleNamespace
    from PySide6.QtGui import QGuiApplication
    from localrecorder.app import App
    app = _app()
    screen = QGuiApplication.primaryScreen().availableGeometry()
    p, _ = _panel()
    fake = SimpleNamespace(panel=p, s=SimpleNamespace(x=screen.center().x(), y=screen.center().y()))
    App.show_panel(fake)
    app.processEvents()
    f = p.frameGeometry()
    assert screen.right() - f.right() < 40 and screen.bottom() - f.bottom() < 40, f.getRect()
    p.close()


def test_todos_are_ticks_under_the_timeline_that_say_what_and_play_it():
    """Todo B, 2026-12-05: a ✓ under the bar where each to-do was said; hover says it, click plays."""
    from PySide6.QtCore import Qt
    from test_marks import _mouse
    w, _, _ = _notes_window(NOTES)
    w.show()
    _app().processEvents()
    bar = w.todobar
    assert bar.isVisible() and _on_screen(w, bar).y() > _on_screen(w, w.slider).y()
    assert "To do" in bar.tip(0) and "send a breakdown by Friday" in bar.tip(0)
    x = bar.x_of(0.0)
    _mouse(bar, "press", x, 6, Qt.MouseButton.LeftButton)
    _mouse(bar, "release", x, 6, Qt.MouseButton.NoButton)
    assert w.player.played == [0.0]
    w.close()


def test_no_todos_no_tick_row():
    w, _, _ = _notes_window(dict(NOTES, todos=[]))
    w.show()
    _app().processEvents()
    assert not w.todobar.isVisible()
    w.close()


def test_waiting_fors_are_hourglasses_in_the_same_row_that_say_what_and_play_it():
    """Waiting A, 2026-12-05: a ⧗ beside the to-dos' ✓ under the bar."""
    from PySide6.QtCore import Qt
    from test_marks import _mouse
    waiting = [{"at": 3.0, "who": "Others", "text": "the contract from legal", "done": False}]
    w, _, _ = _notes_window(dict(NOTES, todos=[], waiting=waiting))
    w.show()
    _app().processEvents()
    bar = w.todobar
    assert bar.isVisible()
    assert "Waiting for" in bar.tip(0) and "the contract from legal" in bar.tip(0)
    x = bar.x_of(3.0)
    _mouse(bar, "press", x, 6, Qt.MouseButton.LeftButton)
    _mouse(bar, "release", x, 6, Qt.MouseButton.NoButton)
    assert w.player.played == [3.0]
    w.close()


def _notice_app(tmp_path, tx="ready", summary="busy"):
    from types import SimpleNamespace
    from localrecorder.windows import Notice
    _app()
    wav = tmp_path / "2026-12-05 140200 - Weekly sync - 1A2B3C4D.wav"
    wav.write_bytes(b"")
    opened, told = [], []
    fake = SimpleNamespace(notice=Notice(), notice_wav=str(wav), notice_tx=lambda w: tx, state="Ready",
                           open_player=lambda w, *a, **k: opened.append(str(w)), has_tray=True,
                           notify=lambda text, warning=False: told.append(text), update_news="", click_wav="",
                           summary_of=lambda w: summary, nt_part=2, nt_parts=5, nt_download="")
    return fake, wav, opened, told


def test_the_recording_window_stays_open_while_the_summary_is_written(tmp_path):
    """No gap between the transcript and the summary (2026-12-06); nothing opens by itself."""
    from localrecorder.app import App
    fake, wav, opened, _ = _notice_app(tmp_path, summary="busy")
    fake.notice.show()
    App.update_notice(fake)
    assert fake.notice.isVisible() and opened == []
    assert (fake.notice.heading.text(), fake.notice.button.text()) == ("Writing summary", "Open transcript")
    assert fake.notice.line.text() == "Part 2 of 5"


def test_summary_ready_shows_in_the_recording_window_and_opens_the_summary(tmp_path):
    from localrecorder.app import App
    fake, wav, opened, _ = _notice_app(tmp_path, summary="ready")
    fake.notice.show()
    App.update_notice(fake)
    assert (fake.notice.heading.text(), fake.notice.button.text()) == ("Summary ready", "Open summary")
    App.notice_primary(fake)
    assert opened == [str(wav)] and not fake.notice.isVisible()


def test_without_a_summary_coming_the_recording_window_closes(tmp_path):
    from localrecorder.app import App
    fake, wav, opened, _ = _notice_app(tmp_path, summary="")
    fake.notice.show()
    App.update_notice(fake)
    assert not fake.notice.isVisible() and opened == []


def test_a_click_on_summary_ready_opens_the_summary_even_once_shrunk(tmp_path):
    from localrecorder.app import App
    fake, wav, opened, told = _notice_app(tmp_path)
    App.offer(fake, wav=str(wav), summary=True)
    assert told == ["Summary ready: Weekly sync. Click to open."]
    wav.unlink()
    wav.with_suffix(".m4a").write_bytes(b"")
    App.message_clicked(fake)
    assert opened == [str(wav.with_suffix(".m4a"))]


def test_recording_window_is_on_top_only_while_recording():
    from PySide6.QtCore import Qt
    from localrecorder.windows import Notice
    _app()
    w = Notice()
    on_top = lambda: bool(w.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
    assert not on_top()
    w.keep_on_top(True)
    assert on_top()
    w.keep_on_top(False)
    assert not on_top()


def test_the_summary_window_lists_every_recording_to_switch_to(tmp_path):
    """Recordings ▾ beside ⋯ (2026-12-06): newest first under their day, this one ticked; a
    pick switches to it, and All recordings... opens the full list with search."""
    import datetime
    from localrecorder import states
    now = datetime.datetime.now().replace(second=0, microsecond=0)
    this = tmp_path / "a.wav"
    other = tmp_path / "b.m4a"
    listed = [(other, now), (this, now - datetime.timedelta(days=1))]
    w, _, _ = _notes_window(NOTES, recordings=lambda: listed)
    w.wav = str(this)
    picked, everything = [], []
    w.switch.connect(picked.append)
    w.all_recordings.connect(lambda: everything.append(1))
    menu = w.recordings_button.menu()
    w.fill_recordings()
    texts = [a.text() for a in menu.actions()]
    title = lambda p: __import__("localrecorder.naming", fromlist=["x"]).recording_title(p)[0]
    assert texts == ["Today", "%s  %s" % (title(other), now.strftime("%H:%M")),
                     "Yesterday", "%s  %s" % (title(this), (now - datetime.timedelta(days=1)).strftime("%H:%M")),
                     "", "All recordings..."]
    assert [a.isChecked() for a in menu.actions()] == [False, False, False, True, False, False]
    menu.actions()[1].trigger()
    menu.actions()[-1].trigger()
    assert picked == [str(other)] and everything == [1]
    w.close()


def test_settings_offer_to_keep_the_ai_loaded_and_say_what_it_costs(monkeypatch):
    """Off by default: the memory is free between jobs. On: the next transcript and summary start
    sooner (2026-12-06)."""
    from localrecorder import states
    from localrecorder.settings import Settings
    d = _settings(monkeypatch)
    assert d.keep_models.text() == states.KEEP_AI[0] and not d.keep_models.isChecked()
    assert any(states.KEEP_AI[1] == t for t in _texts(d))
    d.keep_models.setChecked(True)
    d.values().save()
    assert Settings.load().keep_models
    d.done(0)
