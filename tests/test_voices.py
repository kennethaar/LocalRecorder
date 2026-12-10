"""Voices: the people on the Others side told apart, and named once the user named them."""
import json
import os

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

RATE = 16000


def _call(lines):
    """lines: (start, end, speaker, who) -> the transcriber's rows and an Others channel where each
    person's lines carry a level of their own, which the fake print below turns into a voice."""
    rows, channel = [], np.zeros(int(max(e for _, e, _, _ in lines) * RATE) + RATE, np.float32)
    for start, end, speaker, who in lines:
        rows.append("%.3f\t%.3f\t%s\t%s said this" % (start, end, speaker, who or "I"))
        if speaker == "Others":
            channel[int(start * RATE):int(end * RATE)] = {"anna": 0.1, "lars": 0.2, "kim": 0.3}[who]
    return rows, channel


VOICE = {1: [1, 0, 0, 0], 2: [0, 1, 0, 0], 3: [0, 0, 1, 0]}


def _print_of(clip):
    """A fake voiceprint: the level says who it is, with a little noise like a real one."""
    level = round(float(np.abs(clip).mean()) * 10)
    noise = np.random.default_rng(len(clip)).normal(0, 0.05, 4)
    return np.array(VOICE[level], np.float32) + noise


def _speakers(rows):
    return [r.split("\t")[2] for r in rows]


def test_each_voice_on_the_other_side_gets_a_number_in_the_order_they_first_speak():
    from localrecorder import voices
    rows, channel = _call([(0, 4, "Others", "lars"), (5, 7, "Me", None), (8, 12, "Others", "anna"),
                           (13, 17, "Others", "lars"), (18, 22, "Others", "anna")])
    out, _ = voices.label(rows, channel, _print_of, {})
    assert _speakers(out) == ["Voice 1", "Me", "Voice 2", "Voice 1", "Voice 2"]
    assert [r.split("\t")[3] for r in out] == [r.split("\t")[3] for r in rows]


def test_a_voice_the_user_named_before_gets_its_name():
    from localrecorder import voices
    rows, channel = _call([(0, 4, "Others", "lars"), (8, 12, "Others", "anna")])
    out, prints = voices.label(rows, channel, _print_of, {"Anna": [VOICE[1]]})
    assert _speakers(out) == ["Voice 1", "Anna"]
    assert set(prints) == {"Voice 1", "Anna"}


def test_a_short_line_joins_the_voice_it_sounds_like():
    from localrecorder import voices
    rows, channel = _call([(0, 4, "Others", "lars"), (5, 9, "Others", "anna"), (10, 10.6, "Others", "lars")])
    out, _ = voices.label(rows, channel, _print_of, {})
    assert _speakers(out) == ["Voice 1", "Voice 2", "Voice 1"]


def test_a_voice_heard_for_a_moment_only_is_not_a_person_of_its_own():
    from localrecorder import voices
    rows, channel = _call([(0, 5, "Others", "lars"), (6, 11, "Others", "lars"), (12, 13.5, "Others", "kim")])
    out, _ = voices.label(rows, channel, _print_of, {})
    assert _speakers(out) == ["Voice 1", "Voice 1", "Voice 1"]


def test_with_nothing_long_enough_to_tell_others_stays_others():
    from localrecorder import voices
    rows, channel = _call([(0, 0.5, "Others", "lars"), (1, 3, "Me", None)])
    assert voices.label(rows, channel, _print_of, {})[0] == rows


def test_the_voiceprint_follows_the_pitch_of_the_sound():
    """The model's input: 80 energies per 10 ms, as Kaldi makes them. A 1 kHz tone is loudest in
    the band around 1 kHz."""
    from localrecorder import voices
    t = np.arange(RATE) / RATE
    feats = voices.fbank(0.3 * np.sin(2 * np.pi * 1000 * t))
    assert feats.shape == (98, 80)
    mel = lambda f: 1127 * np.log(1 + f / 700)
    expected = (mel(1000) - mel(20)) / ((mel(8000) - mel(20)) / 81) - 1
    assert abs(int(feats.mean(axis=0).argmax()) - expected) <= 1


def test_a_typed_name_cannot_break_the_transcript_or_mean_a_side():
    from localrecorder import voices
    assert voices.clean_name("  Anna:\tBerg \n") == "Anna Berg"
    assert voices.clean_name("Me") == ""
    assert voices.clean_name("others") == ""
    assert voices.clean_name("Voice 3") == ""


def _transcribed(folder):
    from localrecorder import notes, transcript
    wav = folder / "2026-12-10 101500 - Weekly - 0A1B2C3D.m4a"
    wav.write_bytes(b"")
    tsv = folder / "out.tsv"
    tsv.write_text("0.000\t2.000\tVoice 1\tWe are ten percent over.\n"
                   "2.500\t4.000\tMe\tI'll send the report.\n"
                   "5.000\t7.000\tVoice 2\tMostly travel.\n", encoding="utf-8")
    (folder / "out.tsv.voices").write_text(json.dumps({"Voice 1": [1, 0, 0, 0], "Voice 2": [0, 1, 0, 0]}), encoding="utf-8")
    transcript.write(wav, tsv)
    notes.write(wav, {"summary": "", "todos": [{"at": 0.0, "who": "Voice 1", "text": "check travel", "done": False}],
                      "waiting": [], "topics": []})
    return wav


def test_the_prints_of_a_transcript_are_kept_beside_the_recording(tmp_path):
    from localrecorder import voices
    wav = _transcribed(tmp_path)
    assert set(voices.read_prints(wav)) == {"Voice 1", "Voice 2"}
    assert not (tmp_path / "out.tsv.voices").exists()


def test_naming_a_voice_renames_it_in_the_transcript_and_remembers_it(tmp_path):
    from localrecorder import notes, transcript, voices
    wav = _transcribed(tmp_path)
    segs = voices.name_voice(wav, "Voice 1", "Anna")
    assert [s.speaker for s in segs] == ["Anna", "Me", "Voice 2"]
    assert "Anna: We are ten percent over." in wav.with_suffix(".txt").read_text(encoding="utf-8")
    assert [s.speaker for s in transcript.parse_srt(wav.with_suffix(".srt").read_text(encoding="utf-8"))] == ["Anna", "Me", "Voice 2"]
    assert notes.read(wav)["todos"][0]["who"] == "Anna"
    assert voices.names() == ["Anna"]
    assert set(voices.read_prints(wav)) == {"Anna", "Voice 2"}


def test_forget_takes_a_name_off_the_list(tmp_path):
    from localrecorder import voices
    voices.remember("Anna", [1, 0, 0, 0])
    voices.remember("Lars", [0, 1, 0, 0])
    voices.forget("Anna")
    assert voices.names() == ["Lars"]
    assert list(voices.load()) == ["Lars"]


def test_the_prints_follow_a_renamed_recording(tmp_path):
    from localrecorder import naming, voices
    wav = _transcribed(tmp_path)
    new = naming.rename_recording(wav, "Budget")
    assert set(voices.read_prints(new)) == {"Voice 1", "Voice 2"}


def test_when_voices_cannot_be_told_apart_the_transcript_still_comes(monkeypatch):
    from localrecorder import transcribe

    def broken(threads):
        raise RuntimeError("Could not reach the speech model download.")
    rows = ["0.000\t4.000\tOthers\tHello.", "5.000\t6.000\tMe\tHi."]
    out, prints = transcribe.tell_voices(rows, np.ones(8 * RATE, np.float32) * 0.1, 2, embedder=broken)
    assert out == rows and prints == {}


# ------------------------------------------------------------------ what the user sees
def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class _Silent:
    duration, position, playing, error = 10.0, 0.0, False, ""

    def pause(self):
        pass

    def seek(self, seconds):
        self.position = seconds

    def play(self, seconds=None):
        pass


def _window(named):
    from localrecorder import transcript
    from localrecorder.windows import TranscriptWindow
    _app()
    segs = transcript.parse_rows(["0.0\t2.0\tAnna\tWe are over.", "2.5\t4.0\tMe\tWhy?", "5.0\t7.0\tVoice 2\tTravel."])
    w = TranscriptWindow("Weekly", segs, _Silent(), lambda: True, lambda: None, lambda: None, lambda: None,
                         lambda: None, name_voice=named.append)
    w.resize(1120, 750)
    return w


def test_an_unknown_voice_shows_as_a_question_mark_and_a_known_one_by_name():
    w = _window([])
    texts = w.scroll.texts()
    assert any(t.endswith("Anna") for t in texts)
    assert any(t.endswith("? 2") for t in texts)
    assert not any("Voice 2" in t for t in texts)
    w.close()


def _press_enter_on(w, ending):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QTextCursor
    from PySide6.QtTest import QTest
    n = next(i for i, t in enumerate(w.scroll.texts()) if t.endswith(ending))
    c = w.scroll.textCursor()
    c.setPosition(w.scroll.document().findBlockByNumber(n).position(), QTextCursor.MoveMode.MoveAnchor)
    w.scroll.setTextCursor(c)
    QTest.keyClick(w.scroll, Qt.Key.Key_Return)


def test_a_voice_heading_asks_who_it_is_and_me_does_not():
    named = []
    w = _window(named)
    _press_enter_on(w, "? 2")
    _press_enter_on(w, "Anna")
    _press_enter_on(w, "Me")
    assert named == ["Voice 2", "Anna"]
    w.close()


def test_a_named_voice_shows_in_the_open_transcript():
    from localrecorder import transcript
    w = _window([])
    w.set_segments(transcript.parse_rows(["0.0\t2.0\tAnna\tWe are over.", "2.5\t4.0\tMe\tWhy?", "5.0\t7.0\tLars\tTravel."]))
    assert any(t.endswith("Lars") for t in w.scroll.texts())
    assert not any(t.endswith("? 2") for t in w.scroll.texts())
    w.close()


def _settings(monkeypatch):
    from localrecorder import devices, shortcut
    from localrecorder.settings import Settings
    from localrecorder.windows import SettingsDialog
    monkeypatch.setattr(devices, "speakers", lambda: [])
    monkeypatch.setattr(devices, "microphones", lambda: [])
    monkeypatch.setattr(shortcut, "available", lambda: False)
    _app()
    return SettingsDialog(Settings.load())


def test_settings_lists_the_named_voices_and_forgets_one_on_save(monkeypatch):
    from PySide6.QtWidgets import QAbstractButton, QLabel
    from localrecorder import voices
    voices.remember("Lars", [0, 1, 0, 0])
    voices.remember("Anna", [1, 0, 0, 0])
    d = _settings(monkeypatch)
    shown = [l.text() for l in d.findChildren(QLabel) if l.isVisibleTo(d)]
    assert "Voices" in shown and "Anna" in shown and "Lars" in shown
    forget = [b for b in d.findChildren(QAbstractButton) if b.text() == "Forget" and b.isVisibleTo(d)]
    assert len(forget) == 2
    forget[0].click()   # Anna, first in a-z
    assert voices.names() == ["Anna", "Lars"]   # not before Save
    assert "Anna" not in [l.text() for l in d.findChildren(QLabel) if l.isVisibleTo(d)]
    d.values()
    assert voices.names() == ["Lars"]
    d.reject()


def test_settings_without_named_voices_says_how_to_name_one(monkeypatch):
    from PySide6.QtWidgets import QLabel
    d = _settings(monkeypatch)
    shown = [l.text() for l in d.findChildren(QLabel) if l.isVisibleTo(d)]
    assert "Voices" in shown
    assert any("?" in t and "transcript" in t for t in shown)
    d.reject()


def test_the_real_model_tells_two_voices_apart():
    """Only where the model is on this PC already (it is fetched on the first transcript)."""
    import pytest
    from localrecorder import voices
    try:
        from huggingface_hub import try_to_load_from_cache
    except ImportError:
        pytest.skip("no huggingface_hub")
    path = try_to_load_from_cache(voices.REPO, voices.FILE, revision=voices.REVISION)
    if not isinstance(path, str):
        pytest.skip("the voice model is not on this PC")
    assert voices.check_model(path)
    e = voices.Embedder(path)
    t = np.arange(3 * RATE) / RATE
    low = e.print_of(0.2 * np.sin(2 * np.pi * 150 * t) * (1 + np.sin(2 * np.pi * 3 * t)))
    again = e.print_of(0.2 * np.sin(2 * np.pi * 150 * t + 1) * (1 + np.sin(2 * np.pi * 3 * t + 1)))
    assert low.shape == (256,) and float(low @ again) > 0.8


def test_typing_a_name_for_a_voice_changes_the_open_transcript_and_its_files(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QInputDialog
    from localrecorder import voices
    from localrecorder.app import App
    _app()
    wav = _transcribed(tmp_path)
    asked = []
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (asked.append(a[2]), ("  Anna ", True))[1])
    shown = {}
    win = SimpleNamespace(wav=str(wav), set_segments=lambda segs: shown.setdefault("segs", segs),
                          set_notes=lambda n: shown.setdefault("notes", n))
    App.name_voice(SimpleNamespace(tx=None, tx_wav=""), win, "Voice 1")
    assert asked == ["Who is this?"]
    assert [s.speaker for s in shown["segs"]] == ["Anna", "Me", "Voice 2"]
    assert shown["notes"]["todos"][0]["who"] == "Anna"
    assert "Anna: We are ten percent over." in wav.with_suffix(".txt").read_text(encoding="utf-8")
    assert voices.names() == ["Anna"]


def test_a_voice_cannot_be_named_while_its_call_is_transcribed_again(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QInputDialog
    from localrecorder.app import App
    _app()
    wav = _transcribed(tmp_path)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Anna", True))
    win = SimpleNamespace(wav=str(wav), set_segments=lambda segs: None, set_notes=lambda n: None)
    App.name_voice(SimpleNamespace(tx=object(), tx_wav=str(wav)), win, "Voice 1")
    assert "Voice 1: We are ten percent over." in wav.with_suffix(".txt").read_text(encoding="utf-8")
