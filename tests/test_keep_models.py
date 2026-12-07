"""Settings: Keep the AI loaded (2026-12-06). On, the transcriber and the summary helper stay
up between jobs with their models loaded, so the next one starts at once; off, each job has its
own helper and the memory is free when it ends."""
import json
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal


class FakeChild(QObject):
    line = Signal(str)
    finished = Signal(int, str)
    made = []

    def __init__(self):
        super().__init__()
        self.args, self.written, self.closed = None, [], False
        FakeChild.made.append(self)

    @property
    def running(self):
        return not self.closed

    def start(self, args, low_priority=False):
        self.args = args

    def write(self, text):
        self.written.append(json.loads(text))

    def close_input(self):
        self.closed = True


def _app(monkeypatch, keep):
    from PySide6.QtWidgets import QApplication
    from localrecorder import child
    from localrecorder.app import App
    QApplication.instance() or QApplication([])
    FakeChild.made = []
    monkeypatch.setattr(child, "Child", FakeChild)
    fake = SimpleNamespace(s=SimpleNamespace(keep_models=keep), kept={})
    fake.park = lambda kind, proc: App.park(fake, kind, proc)
    done = []
    run = lambda args: App.run_helper(fake, "tx", "localrecorder.transcribe", args,
                                      lambda p, line: None, lambda p, code, err: done.append(code))
    return fake, run, done


def test_kept_loaded_the_next_transcript_goes_to_the_same_helper(monkeypatch):
    from localrecorder.app import App
    fake, run, done = _app(monkeypatch, keep=True)
    first = run(["a.wav", "out.tsv"])
    first.line.emit(json.dumps({"state": "Done"}))
    second = run(["b.wav", "out.tsv"])
    assert second is first and len(FakeChild.made) == 1 and first.args[-1] == "--stay"
    assert first.written == [["a.wav", "out.tsv"], ["b.wav", "out.tsv"]] and done == [0]
    second.line.emit(json.dumps({"state": "Error", "detail": "x"}))
    assert done == [0, 1] and not first.closed
    fake.s.keep_models = False   # turned off in Settings: the memory is given back
    App.let_models_go(fake)
    assert first.closed


def test_not_kept_each_transcript_has_its_own_helper(monkeypatch):
    fake, run, done = _app(monkeypatch, keep=False)
    first = run(["a.wav", "out.tsv"])
    first.line.emit(json.dumps({"state": "Done"}))
    first.finished.emit(0, "")
    second = run(["b.wav", "out.tsv"])
    assert second is not first and first.args[-2:] == ["a.wav", "out.tsv"] and first.written == []
    assert done == [0] and fake.kept == {}
