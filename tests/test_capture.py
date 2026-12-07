"""The capture helper: Others on the left, Me on the right, paced by the PC clock, saved on stop
and kept (as incomplete) when the app goes away."""
import json
import os
import threading
import time
import wave as pywave

import numpy as np
import pytest

from localrecorder import capture, devices


class FakeDevice:
    """Delivers a sine at freq and amp, in real time, at rate_factor of its nominal speed."""

    def __init__(self, name, freq, amp, rate_factor=1.0, fail=False, opens_in=0.0):
        self.id = self.name = name
        self.freq, self.amp, self.rate_factor, self.fail = freq, amp, rate_factor, fail
        self.opens_in = opens_in

    def recorder(self, samplerate, channels, blocksize):
        dev = self

        class R:
            def __enter__(self):
                if dev.fail:
                    raise RuntimeError("device gone")
                time.sleep(dev.opens_in)
                self.t = 0
                self.start = time.monotonic()
                return self

            def __exit__(self, *a):
                return False

            def record(self, numframes):
                due = self.start + (self.t + numframes) / samplerate / dev.rate_factor
                time.sleep(max(0.0, due - time.monotonic()))
                n = np.arange(self.t, self.t + numframes)
                self.t += numframes
                s = (dev.amp * np.sin(2 * np.pi * dev.freq * n / samplerate)).astype(np.float32)
                return np.stack([s, s], axis=1)

        return R()


@pytest.fixture
def fake_devices(monkeypatch):
    mic = FakeDevice("Headset mic", 300, 0.25)
    spk = FakeDevice("Speakers", 1000, 0.5)
    monkeypatch.setattr(devices, "microphone", lambda device_id="", not_id="": mic)
    monkeypatch.setattr(devices, "outputs", lambda chosen="": ([spk], ""))
    monkeypatch.setattr(devices, "loopback", lambda s: s)
    return mic, spk


def run_capture(monkeypatch, capsys, out, seconds, close_instead=False, **kw):
    r, w = os.pipe()
    monkeypatch.setattr("sys.stdin", os.fdopen(r, "r"))
    wf = os.fdopen(w, "w")

    def later():
        time.sleep(seconds)
        if not close_instead:
            wf.write("stop\n")
            wf.flush()
        wf.close()

    threading.Thread(target=later, daemon=True).start()
    code = capture.run(str(out), **kw)
    msgs = [json.loads(l) for l in capsys.readouterr().out.splitlines()]
    return code, msgs


def channels(path):
    with pywave.open(str(path)) as r:
        d = np.frombuffer(r.readframes(r.getnframes()), "<i2").reshape(-1, 2) / 32768
    return d[:, 0], d[:, 1]


def dominant(x):
    spec = np.abs(np.fft.rfft(x))
    return np.argmax(spec) * 48000 / len(x)


def test_others_left_me_right_and_saved_on_stop(tmp_path, monkeypatch, capsys, fake_devices):
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    code, msgs = run_capture(monkeypatch, capsys, out, 2.0)
    assert code == 0
    states = [m["state"] for m in msgs if "state" in m]
    assert states == ["Recording", "Saved"]
    saved = msgs[-1]
    assert saved["path"].endswith("ABCDEF12.wav") and not out.exists()
    assert any("levels" in m and m["levels"][0] > 80 and m["levels"][1] > 60 for m in msgs)
    left, right = channels(saved["path"])
    assert 1.6 < len(left) / 48000 < 2.3
    mid = slice(len(left) // 4, 3 * len(left) // 4)
    assert abs(dominant(left[mid]) - 1000) < 5 and abs(np.abs(left[mid]).max() - 0.5) < 0.01
    assert abs(dominant(right[mid]) - 300) < 5 and abs(np.abs(right[mid]).max() - 0.25) < 0.01


def test_in_a_call_others_is_only_the_call_app(tmp_path, monkeypatch, capsys, fake_devices):
    from localrecorder import callaudio
    teams = FakeDevice("Teams (process 200)", 700, 0.4)
    monkeypatch.setattr(callaudio, "targets", lambda app: [teams] if app == "Teams" else [])
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    code, msgs = run_capture(monkeypatch, capsys, out, 2.0, app="Teams")
    recording = [m for m in msgs if m.get("state") == "Recording"][0]
    assert recording["others"] == "Teams"
    left, _ = channels(msgs[-1]["path"])
    mid = left[len(left) // 4: 3 * len(left) // 4]
    assert abs(dominant(mid) - 700) < 5 and abs(np.abs(mid).max() - 0.4) < 0.01   # Teams, not the speakers


def test_when_the_call_app_cannot_be_singled_out_the_speakers_are_recorded(tmp_path, monkeypatch, capsys, fake_devices):
    from localrecorder import callaudio
    monkeypatch.setattr(callaudio, "targets", lambda app: [])
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    code, msgs = run_capture(monkeypatch, capsys, out, 2.0, app="Teams")
    assert [m for m in msgs if m.get("state") == "Recording"][0]["others"] == ""
    left, _ = channels(msgs[-1]["path"])
    assert abs(dominant(left[len(left) // 4: 3 * len(left) // 4]) - 1000) < 5


def test_app_gone_keeps_the_audio_as_incomplete(tmp_path, monkeypatch, capsys, fake_devices):
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    code, msgs = run_capture(monkeypatch, capsys, out, 1.0, close_instead=True)
    last = msgs[-1]
    assert last["state"] == "Incomplete" and last["path"].endswith("ABCDEF12 - Incomplete.wav")
    assert "app closed" in last["note"]


def _ready_helper(monkeypatch, capsys, lines):
    """The helper started with the app (--ready): loaded, it waits; "open {...}" opens the
    devices when the panel asks, "go <path>" records."""
    r, w = os.pipe()
    monkeypatch.setattr("sys.stdin", os.fdopen(r, "r"))
    wf = os.fdopen(w, "w")

    def later():
        for line, wait in lines:
            time.sleep(wait)
            wf.write(line + "\n")
            wf.flush()
        wf.close()

    threading.Thread(target=later, daemon=True).start()
    code = capture.main(["--ready"])
    return code, [json.loads(l) for l in capsys.readouterr().out.splitlines()]


def test_a_helper_started_ahead_records_once_told_where(tmp_path, monkeypatch, capsys, fake_devices):
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    code, msgs = _ready_helper(monkeypatch, capsys, [("go " + str(out), 0.3), ("stop", 1.5)])
    assert code == 0 and [m["state"] for m in msgs if "state" in m] == ["Recording", "Saved"]
    assert msgs[-1]["path"].endswith("ABCDEF12.wav")


def test_a_helper_started_ahead_and_not_needed_writes_nothing(tmp_path, monkeypatch, capsys, fake_devices):
    code, msgs = _ready_helper(monkeypatch, capsys, [("quit", 0.2)])
    written = [p for p in tmp_path.iterdir() if p.name != "home"]   # home: the app's log, not a recording
    assert code == 0 and msgs == [] and written == []


def test_a_helper_started_ahead_records_from_the_instant_of_go(tmp_path, monkeypatch, capsys, fake_devices):
    """They agreed: Record waited for the devices to open (2026-12-05). Opened while asking,
    the recording holds all from the click on, and nothing from before it."""
    for d in fake_devices:
        d.opens_in = 1.0
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    code, msgs = _ready_helper(monkeypatch, capsys, [(OPEN, 0.1), ("go " + str(out), 2.0), ("stop", 1.0)])
    assert code == 0 and msgs[-1]["state"] == "Saved"
    left, _ = channels(msgs[-1]["path"])
    assert 0.8 < len(left) / 48000 < 1.3, len(left) / 48000


OPEN = "open " + json.dumps({"mic": "", "speakers": "", "only_me": False, "app": ""})


def test_a_helper_loaded_at_start_opens_nothing_until_asked(tmp_path, monkeypatch, capsys, fake_devices):
    """Loaded with the app (2026-12-05), it opens no device until the panel asks."""
    opened = []
    monkeypatch.setattr(devices, "microphone", lambda device_id="", not_id="": opened.append(1))
    code, msgs = _ready_helper(monkeypatch, capsys, [("quit", 0.3)])
    assert code == 0 and msgs == [] and opened == []


def test_the_open_line_says_who_is_recorded(tmp_path, monkeypatch, capsys, fake_devices):
    """The settings and the call app go with "open", not with the start: they change after it."""
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    only_me = "open " + json.dumps({"mic": "", "speakers": "", "only_me": True, "app": ""})
    code, msgs = _ready_helper(monkeypatch, capsys, [(only_me, 0.1), ("go " + str(out), 0.5), ("stop", 1.0)])
    left, right = channels(msgs[-1]["path"])
    assert np.abs(left).max() == 0 and np.abs(right).max() > 0.2


def test_only_me_writes_silence_on_the_left(tmp_path, monkeypatch, capsys, fake_devices):
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    code, msgs = run_capture(monkeypatch, capsys, out, 1.0, only_me=True)
    left, right = channels(msgs[-1]["path"])
    assert np.abs(left).max() == 0 and np.abs(right).max() > 0.2
    assert msgs[0]["detail"].endswith("/ only me")


def test_a_file_that_is_full_ends_as_saved_and_says_so(tmp_path, monkeypatch, capsys, fake_devices):
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    code, msgs = run_capture(monkeypatch, capsys, out, 5.0, max_seconds=1.0)
    assert msgs[-1]["state"] == "Saved" and msgs[-1]["full"] is True
    left, _ = channels(msgs[-1]["path"])
    assert abs(len(left) / 48000 - 1.0) < 0.05


def test_no_speakers_is_an_error_and_leaves_no_file(tmp_path, monkeypatch, capsys, fake_devices):
    monkeypatch.setattr(devices, "outputs", lambda chosen="": ([], ""))
    out = tmp_path / "x.partial.wav"
    code, msgs = run_capture(monkeypatch, capsys, out, 0.5)
    assert code == 1 and msgs[-1]["state"] == "Error" and "No speaker" in msgs[-1]["detail"]
    assert not list(tmp_path.glob("*.wav"))


def test_a_device_running_fast_is_trimmed_not_ahead(tmp_path, monkeypatch, capsys, fake_devices):
    """A device whose clock runs 5 % fast must not drift: at most a second waits."""
    mic, spk = fake_devices
    spk.rate_factor = 1.05
    out = tmp_path / "2026-12-02 090507 - A - ABCDEF12.partial.wav"
    code, msgs = run_capture(monkeypatch, capsys, out, 3.0)
    assert msgs[-1]["state"] == "Saved"
    left, right = channels(msgs[-1]["path"])
    assert len(left) == len(right)


def test_feed_trims_the_oldest_audio_when_more_than_a_second_waits():
    f = capture.Feed("x", FakeDevice("x", 1, 1, fail=True))
    f.thread.join(1)
    f.add(np.ones(3 * 48000, np.float32))
    got = f.read(4800)
    assert len(got) == 4800 and f.dropped == 48     # 1 % of the read
    f.chunks.clear()
    f.buffered = 0
    assert np.all(f.read(480) == 0)                 # nothing there: silence, not a stall


@pytest.mark.skipif(not os.environ.get("LOCALRECORDER_LIVE"), reason="set LOCALRECORDER_LIVE=1 to use the real sound devices")
def test_live_devices_record_what_the_speakers_play(tmp_path, monkeypatch, capsys):
    import soundcard as sc
    out = tmp_path / "2026-12-02 090507 - Live - ABCDEF12.partial.wav"

    from quiet_tone import FREQ, inaudible_tone

    def tone():
        time.sleep(1.0)
        sc.default_speaker().play(inaudible_tone(1.0), samplerate=48000)

    threading.Thread(target=tone, daemon=True).start()
    code, msgs = run_capture(monkeypatch, capsys, out, 3.5)
    assert msgs[-1]["state"] == "Saved", msgs
    left, _ = channels(msgs[-1]["path"])
    assert np.abs(left).max() > 0.05, "the speakers' tone did not reach Others"
    assert abs(dominant(left) - FREQ) < 50


def test_a_recording_into_a_folder_with_norwegian_letters_is_saved(tmp_path):
    """Bjørnar's PC (2026-12-07): the app sent the path in "go" as Bjørnar, the helper read it in
    the Windows code page as BjÃ¸rnar, and every recording failed. A real helper, started as the
    app starts it, records into a folder with æ, ø and å."""
    from PySide6.QtWidgets import QApplication
    from localrecorder import child
    app = QApplication.instance() or QApplication([])

    def until(done, timeout=30.0):
        end = time.monotonic() + timeout
        while not done() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        return done()
    folder = tmp_path / "Bjørnar æå"
    folder.mkdir()
    out = folder / "2026-12-07 090057 - Call in Teams - 96A54DAD.partial.wav"
    here = os.path.dirname(os.path.abspath(__file__))
    script = ("import sys; sys.path.insert(0, %r)\n"
              "from test_capture import FakeDevice\n"
              "from localrecorder import capture, devices\n"
              "mic, spk = FakeDevice('Mic', 300, 0.25), FakeDevice('Speakers', 1000, 0.5)\n"
              "devices.microphone = lambda device_id='', not_id='': mic\n"
              "devices.outputs = lambda chosen='': ([spk], '')\n"
              "devices.loopback = lambda s: s\n"
              "devices._sc = lambda: None\n"
              "sys.exit(capture.main(['--ready']))\n") % here
    c = child.Child()
    got, ended = [], []
    c.line.connect(got.append)
    c.finished.connect(lambda code, err: ended.append((code, err)))
    c.start([child.interpreter(), "-c", script])
    c.write(OPEN + "\n")
    c.write("go %s\n" % out)
    until(lambda: ended or any('"Recording"' in l for l in got))
    time.sleep(0.5)
    c.write("stop\n")
    assert until(lambda: ended)
    msgs = [json.loads(l) for l in got]
    assert msgs and msgs[-1].get("state") == "Saved", (msgs, ended)
    assert (folder / "2026-12-07 090057 - Call in Teams - 96A54DAD.wav").exists()
