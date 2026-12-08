"""The speech engine crashing (2026-12-07): on a 53-minute Teams call the transcriber died with a
stack overflow inside CTranslate2 (exit -1073741571) every time, with 8 pieces at once on 14
threads; with fewer pieces at once it wrote the call down. Python cannot catch such a crash, so the
transcriber remembers what it was trying, and the app starts it again."""
import os
from types import SimpleNamespace

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from localrecorder import transcribe, wav


class Died(BaseException):
    """Stands for the process ending there: no Python code after it runs, as in a native crash."""


def _recording(tmp_path):
    rec = tmp_path / "call.wav"
    me = np.zeros(4 * wav.RATE, np.float32)
    me[wav.RATE:2 * wav.RATE] = 0.3 * np.sin(np.arange(wav.RATE) * 2 * np.pi * 300 / wav.RATE)
    w = wav.Writer(rec)
    w.write((np.stack([np.zeros_like(me), me], 1) * 32767).astype("<i2").tobytes())
    w.close()
    return rec


def _engine(monkeypatch, dies_with):
    """A speech model that dies whenever it gets dies_with pieces at once; the sizes it got."""
    import faster_whisper
    got = []

    class Model:
        def detect_language(self, audio):
            return "no", 1.0, []

    class Pipe:
        def __init__(self, model):
            pass

        def transcribe(self, audio, batch_size, **kw):
            got.append(batch_size)
            if batch_size in dies_with:
                raise Died()
            word = SimpleNamespace(start=1.0, end=2.0, word=" Hei.")
            seg = SimpleNamespace(start=1.0, end=2.0, text=" Hei.", words=[word])
            return iter([seg]), SimpleNamespace(duration=4.0)

    monkeypatch.setattr(transcribe, "load_model", lambda name, threads: Model())
    monkeypatch.setattr(faster_whisper, "BatchedInferencePipeline", Pipe)
    return got


def _run(rec, out, tmp_path):
    try:
        transcribe.main(str(rec), str(out), model_name=transcribe.FULL_MODEL, work_dir=tmp_path)
        return True
    except Died:
        return False


def test_after_a_crash_the_next_try_takes_fewer_pieces_at_once(tmp_path, monkeypatch):
    rec, out = _recording(tmp_path), tmp_path / "out.tsv"
    got = _engine(monkeypatch, dies_with={8, 4})
    assert not _run(rec, out, tmp_path)
    assert not _run(rec, out, tmp_path)
    assert _run(rec, out, tmp_path)
    assert got == [8, 4, 1]
    assert out.read_text(encoding="utf-8").splitlines() == ["1.000\t2.000\tMe\tHei."]
    assert not any((tmp_path / "parts").iterdir())   # nothing left behind


def test_an_ordinary_error_does_not_make_the_next_try_slower(tmp_path, monkeypatch):
    rec, out = _recording(tmp_path), tmp_path / "out.tsv"
    got = _engine(monkeypatch, dies_with=set())
    real = transcribe.rows_of
    monkeypatch.setattr(transcribe, "rows_of", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    try:
        transcribe.main(str(rec), str(out), model_name=transcribe.FULL_MODEL, work_dir=tmp_path)
    except OSError:
        pass
    monkeypatch.setattr(transcribe, "rows_of", real)
    assert _run(rec, out, tmp_path)
    assert got == [8, 8]


# ------------------------------------------------------------------ the app

def _app():
    from PySide6.QtWidgets import QApplication
    from localrecorder.app import App
    QApplication.instance() or QApplication([])
    started, notes = [], []
    fake = SimpleNamespace(tx=None, tx_wav="call.wav", tx_done=False, tx_state="Working", tx_error="",
                           tx_crashes={}, notify=lambda text, warning=False: notes.append(text))
    for name in ("save_queue", "show_state", "update_notice", "transcribe_next", "shrink_next", "index_meaning"):
        setattr(fake, name, lambda: None)
    fake.apply_tx_rename = lambda w: w

    def start(w):
        started.append(w)
        fake.tx, fake.tx_state, fake.tx_error = object(), "Working", ""
    fake.start_transcribe = start

    def crash():
        proc = fake.tx = object()
        App.transcribe_finished(fake, proc, -1073741571, "")
    return fake, crash, started, notes


def test_the_app_starts_a_crashed_transcript_again_twice_without_a_word():
    fake, crash, started, notes = _app()
    crash()
    crash()
    assert started == ["call.wav", "call.wav"] and notes == [] and fake.tx_state == "Working"
    crash()
    assert started == ["call.wav", "call.wav"] and fake.tx_state == "Error"
    assert notes == ["Transcription failed: The transcriber stopped (exit -1073741571). The log has the details."]


def test_the_app_does_not_start_it_again_when_the_transcriber_said_what_went_wrong():
    from localrecorder.app import App
    fake, _, started, notes = _app()
    fake.tx = proc = object()
    fake.tx_error = "The recording could not be read"
    App.transcribe_finished(fake, proc, 1, "")
    assert started == [] and notes == ["Transcription failed: The recording could not be read"]
