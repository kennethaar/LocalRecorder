"""The window process only draws and reacts. On a PC whose virus scanner holds every DLL load and
every new process for seconds, any of them in the window process froze the windows (0.17.7: 11 s
before the panel answered, 10 s before a summary opened). So: no heavy library is ever loaded in
the window process, and starting a helper never waits for it to start."""
import json
import os
import subprocess
import sys
import textwrap
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HEAVY = ("numpy", "av", "soundcard", "cffi", "onnxruntime", "tokenizers", "huggingface_hub", "ssl", "ctranslate2")


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _until(done, timeout=10.0):
    app, end = _app(), time.monotonic() + timeout
    while not done() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    return done()


def test_the_window_process_loads_no_heavy_library(tmp_path):
    """The app shown, a transcript open and playing, Settings and a search: in a fresh process,
    as the user's would be, none of the libraries that take seconds to load."""
    folder = tmp_path / "rec"
    folder.mkdir()
    wav = folder / "2026-12-06 101500 - Weekly - 0000ABCD.wav"
    import wave
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(b"\0\0\0\0" * 48000)
    wav.with_suffix(".srt").write_text("1\n00:00:00,100 --> 00:00:00,900\nMe: Budget review\n", encoding="utf-8")
    wav.with_suffix(".txt").write_text("Budget review", encoding="utf-8")
    script = textwrap.dedent("""
        import json, sys, time
        from PySide6.QtWidgets import QApplication
        qapp = QApplication([])
        from localrecorder.app import App
        from localrecorder.settings import Settings
        s = Settings.load(); s.folder = sys.argv[1]; s.save()
        a = App(qapp)
        end = time.monotonic() + 4
        while time.monotonic() < end:
            qapp.processEvents(); time.sleep(0.01)
        a.open_player(sys.argv[2])
        a.players[sys.argv[2]].player.play(0)
        a.open_recordings()
        a.recordings_window.box.setText("budget")
        a.recordings_window.search()
        d = a.make_settings()
        end = time.monotonic() + 3
        while time.monotonic() < end:
            qapp.processEvents(); time.sleep(0.01)
        d.done(0)
        print(json.dumps(sorted(m for m in sys.modules if m.split(".")[0] in %r)))
        a.engine.close()
    """ % (HEAVY,))
    env = dict(os.environ, LOCALRECORDER_NO_TRAY="1", PYTHONPATH=os.path.join(os.path.dirname(__file__), "..", "src"))
    r = subprocess.run([sys.executable, "-c", script, str(folder), str(wav)], capture_output=True, text=True,
                       env=env, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    loaded = json.loads(r.stdout.strip().splitlines()[-1])
    assert loaded == []


def test_starting_a_helper_never_waits_for_it_to_start(monkeypatch):
    """Windows took 0.5 s to 10 s to start a process on a scanned PC: the window goes on meanwhile,
    and what was written to the helper before it ran still reaches it."""
    from localrecorder import child
    _app()
    real = child.subprocess.Popen

    def slow(*a, **kw):
        time.sleep(1.0)
        return real(*a, **kw)
    monkeypatch.setattr(child.subprocess, "Popen", slow)
    c = child.Child()
    got, ended = [], []
    c.line.connect(got.append)
    c.finished.connect(lambda code, err: ended.append(code))
    started = time.monotonic()
    c.start([sys.executable, "-c", "import sys; print('heard ' + sys.stdin.readline().strip())"])
    c.write("hello\n")
    assert time.monotonic() - started < 0.1
    assert c.running
    assert _until(lambda: ended)
    assert got == ["heard hello"] and ended == [0]
    assert not c.running


def test_a_helper_killed_before_it_started_never_runs(monkeypatch, tmp_path):
    from localrecorder import child
    _app()
    real = child.subprocess.Popen
    monkeypatch.setattr(child.subprocess, "Popen", lambda *a, **kw: (time.sleep(0.5), real(*a, **kw))[1])
    marker = tmp_path / "ran"
    c = child.Child()
    ended = []
    c.finished.connect(lambda code, err: ended.append(code))
    c.start([sys.executable, "-c", "open(%r, 'w').close()" % str(marker)])
    c.kill()
    assert _until(lambda: ended)
    time.sleep(0.5)
    assert not marker.exists()


def test_a_transcript_plays_from_the_line_clicked_at_once():
    """Play shows Pause and the time moves the moment it is clicked, before the engine answers."""
    from localrecorder.engine import RemotePlayer
    sent = []
    p = RemotePlayer("x.wav", 0, send=sent.append, duration=60.0)
    p.play(12.0)
    assert p.playing and 12.0 <= p.position < 12.5
    assert sent[-1]["do"] == "play" and sent[-1]["at"] == 12.0
    time.sleep(0.2)
    assert p.position > 12.1
    p.pause()
    assert not p.playing


def test_a_late_word_from_the_engine_does_not_undo_pause():
    from localrecorder.engine import RemotePlayer
    sent = []
    p = RemotePlayer("x.wav", 0, send=sent.append, duration=60.0)
    p.play(5.0)
    before_pause = sent[-1]["seq"]
    p.pause()
    p.heard({"player": 0, "seq": before_pause, "at": 5.3, "playing": True, "error": ""})
    assert not p.playing
    p.heard({"player": 0, "seq": sent[-1]["seq"], "at": 5.4, "playing": False, "error": ""})
    assert not p.playing and p.position == 5.4


def test_the_engine_plays_and_closes_the_file_when_asked(tmp_path):
    """The engine (its own process) plays a recording to the end, says where it is, and lets the
    file go when asked, so it can be renamed."""
    import struct
    import wave
    from localrecorder import engine
    wav = tmp_path / "a.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(struct.pack("<hh", 1000, 1000) * 24000)

    class Out:
        def play(self, block):
            time.sleep(len(block) / 48000 / 10)   # ten times real time
    said = []
    e = engine.Engine(said.append, output=lambda rate: Out())
    e.handle({"do": "play", "player": 1, "seq": 1, "path": str(wav), "at": 0.0})
    end = time.monotonic() + 5
    while time.monotonic() < end and not any(m.get("player") == 1 and not m["playing"] and m["at"] >= 0.49 for m in said):
        e.report()
        time.sleep(0.01)
    last = [m for m in said if m.get("player") == 1][-1]
    assert not last["playing"] and abs(last["at"] - 0.5) < 0.01
    e.handle({"do": "close", "player": 1, "seq": 2})
    assert {"closed": 1} in said
    wav.rename(tmp_path / "b.wav")   # Windows refuses this while the file is open


def test_the_engine_lists_the_sound_devices(monkeypatch):
    from localrecorder import devices, engine
    monkeypatch.setattr(devices, "speakers", lambda: [devices.Device("s1", "Speakers")])
    monkeypatch.setattr(devices, "microphones", lambda: [devices.Device("m1", "Headset")])
    said = []
    engine.Engine(said.append).handle({"do": "devices"})
    assert said == [{"devices": {"speakers": [["s1", "Speakers"]], "mics": [["m1", "Headset"]]}}]


def test_the_launcher_window_waits_until_the_panel_shows(tmp_path):
    """The launcher's window stays until the app's first window is drawn (2026-12-06): the file
    it waits for appears only once the panel shows."""
    ready = tmp_path / "ready"
    script = textwrap.dedent("""
        import json, os, sys, time
        from PySide6.QtWidgets import QApplication
        qapp = QApplication([])
        from localrecorder.app import App
        from localrecorder.settings import Settings
        Settings.load().save()   # not the first start: no Welcome
        a = App(qapp)
        before = os.path.exists(sys.argv[1])
        end = time.monotonic() + 3
        while time.monotonic() < end and not os.path.exists(sys.argv[1]):
            qapp.processEvents(); time.sleep(0.01)
        print(json.dumps([before, os.path.exists(sys.argv[1]), a.panel.isVisible()]))
        a.engine.close()
    """)
    env = dict(os.environ, LOCALRECORDER_NO_TRAY="1", LOCALRECORDER_READY=str(ready),
               PYTHONPATH=os.path.join(os.path.dirname(__file__), "..", "src"))
    r = subprocess.run([sys.executable, "-c", script, str(ready)], capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert json.loads(r.stdout.strip().splitlines()[-1]) == [False, True, True]


def test_the_launcher_window_closes_at_once_when_no_window_comes(tmp_path, monkeypatch):
    """--help, or the app already running: nothing to wait for."""
    from localrecorder.__main__ import main
    ready = tmp_path / "ready"
    monkeypatch.setenv("LOCALRECORDER_READY", str(ready))
    main(["--help"])
    assert ready.exists()
