"""The windows always answer: slow work (reading every transcript, asking the sound system)
runs off the window thread, and a window thread that is busy anyway is logged with where."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _settle(w, timeout=5.0):
    """Lets the window finish what it does in the background, as the event loop would."""
    app, end = _app(), time.monotonic() + timeout
    while w.busy and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert not w.busy


def _texts(w):
    from PySide6.QtWidgets import QLabel
    return [l.text() for l in w.scroll.widget().findChildren(QLabel)]


def _recording(folder, stamp, title, text):
    wav = folder / ("%s - %s - 0000ABCD.wav" % (stamp, title))
    wav.write_bytes(b"")
    wav.with_suffix(".srt").write_text("1\n00:00:01,000 --> 00:00:03,000\nMe: %s\n" % text, encoding="utf-8")
    wav.with_suffix(".txt").write_text(text, encoding="utf-8")
    return wav


def test_searching_all_recordings_leaves_the_window_answering(tmp_path, monkeypatch):
    from localrecorder import meaning, transcript
    from localrecorder.windows import RecordingsWindow
    _app()
    _recording(tmp_path, "2026-11-03 103000", "Kari one to one", "The budget is late.")
    real = transcript.search_folder
    monkeypatch.setattr(transcript, "search_folder", lambda f, q: (time.sleep(0.5), real(f, q))[1])
    monkeypatch.setattr(meaning, "submit", lambda fn: None)
    w = RecordingsWindow(tmp_path)
    _settle(w)
    w.box.setText("budget")
    started = time.monotonic()
    w.search()
    assert time.monotonic() - started < 0.2
    _settle(w)
    assert any("budget" in t for t in _texts(w))
    w.close()


def test_only_the_last_words_typed_are_shown(tmp_path, monkeypatch):
    from localrecorder import meaning
    from localrecorder.windows import RecordingsWindow
    _app()
    monkeypatch.setattr(meaning, "submit", lambda fn: None)
    _recording(tmp_path, "2026-11-03 103000", "Kari", "The budget is late.")
    _recording(tmp_path, "2026-11-04 103000", "Ola", "Lunch on Friday.")
    w = RecordingsWindow(tmp_path)
    for q in ("budget", "lunch"):
        w.box.setText(q)
        w.search()
    _settle(w)
    texts = _texts(w)
    assert any("Lunch" in t for t in texts) and not any("budget" in t for t in texts)
    w.close()


def test_a_long_list_of_recordings_is_drawn_without_holding_the_window(tmp_path, monkeypatch):
    from localrecorder import meaning
    from localrecorder.windows import RecordingsWindow
    _app()
    monkeypatch.setattr(meaning, "submit", lambda fn: None)
    for k in range(400):
        _recording(tmp_path, "2026-11-%02d 10%02d00" % (k % 28 + 1, k % 60), "Meeting %d" % k, "budget %d" % k)
    w = RecordingsWindow(tmp_path)
    _settle(w)
    w.box.setText("budget")
    w.search()
    _settle(w)
    assert len([t for t in _texts(w) if "budget" in t]) == RecordingsWindow.MAX_LINES
    w.close()


def test_the_call_check_does_not_hold_the_window(monkeypatch):
    from types import SimpleNamespace
    from localrecorder import detect
    from localrecorder.app import App
    from localrecorder.background import Latest
    _app()
    monkeypatch.setattr(detect, "available", lambda: True)
    monkeypatch.setattr(detect, "current_call", lambda mine: (time.sleep(0.5), "Teams")[1])
    seen = []
    fake = SimpleNamespace(s=SimpleNamespace(detect=True), cap=None, call_check=Latest("call check"),
                           call_seen=seen.append)
    started = time.monotonic()
    App.detect_call(fake)
    App.detect_call(fake)   # the next poll while the first still runs: skipped, not queued
    assert time.monotonic() - started < 0.2
    _settle(fake.call_check)
    assert seen == ["Teams"]


def test_a_busy_window_thread_is_logged_with_where_it_was(tmp_path):
    from localrecorder.watchdog import Watchdog
    lines = []
    dog = Watchdog(lines.append, limit=0.1, poll=0.01)
    dog.start()

    def reading_every_transcript():
        time.sleep(0.4)

    dog.beat()
    reading_every_transcript()
    dog.beat()
    time.sleep(0.05)
    dog.stop()
    assert len(lines) == 1
    assert lines[0].startswith("Window thread busy 0.4 s") and "reading_every_transcript" in lines[0]


def test_a_quick_window_thread_logs_nothing():
    from localrecorder.watchdog import Watchdog
    lines = []
    dog = Watchdog(lines.append, limit=0.2, poll=0.01)
    dog.start()
    for _ in range(10):
        dog.beat()
        time.sleep(0.02)
    dog.stop()
    assert lines == []


def test_the_panel_says_what_it_waits_for_while_the_recorder_loads():
    from localrecorder import states
    assert states.panel_lines("Starting").status == "Loading the recorder..."


def test_a_slow_search_says_it_is_searching(tmp_path, monkeypatch):
    from localrecorder import meaning, states, transcript
    from localrecorder.windows import RecordingsWindow
    app = _app()
    _recording(tmp_path, "2026-11-03 103000", "Kari", "The budget is late.")
    real = transcript.search_folder
    monkeypatch.setattr(transcript, "search_folder", lambda f, q: (time.sleep(0.8), real(f, q))[1])
    monkeypatch.setattr(meaning, "submit", lambda fn: None)
    w = RecordingsWindow(tmp_path)
    _settle(w)
    w.box.setText("budget")
    w.search()
    end = time.monotonic() + 0.6
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert w.summary.isVisibleTo(w) and w.summary.text() == states.SEARCHING
    _settle(w)
    assert w.summary.text() != states.SEARCHING
    w.close()
