"""Names and words (mockup B, 2026-12-09): a list in Settings of names and words the calls use.
The speech model is told them, so transcripts spell them that way, while recording and after
Stop; the summary helper is told them too. The speech model reads only so much: the lines
past that are left out, and Settings says so."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_screens import _settings

LIST = "MEPS\nOcab\nNiklas Öjebrandt\nTek-Zence\n"


def test_the_speech_model_is_told_the_words_and_the_title():
    from localrecorder import words
    words.save(LIST)
    p = words.prompt("Budget with Ocab")
    assert all(w in p for w in ("MEPS", "Ocab", "Niklas Öjebrandt", "Tek-Zence", "Budget with Ocab"))


def test_no_words_and_no_title_tell_it_nothing():
    from localrecorder import words
    assert words.prompt("") == ""


def test_a_list_too_long_keeps_its_first_lines_and_says_so():
    from localrecorder import states, words
    long = "".join("Name Number%03d\n" % i for i in range(200))
    words.save(long)
    p = words.prompt("")
    assert "Name Number000" in p and "Name Number199" not in p and len(p) <= words.LIMIT
    assert words.note() == states.WORDS_TOO_LONG
    words.save(LIST)
    assert words.note() == ""


def test_settings_shows_how_many_and_edit_saves_them(monkeypatch):
    from PySide6.QtWidgets import QPushButton
    from localrecorder import words
    words.save(LIST)
    d = _settings(monkeypatch)
    assert d.words_count.text() == "4"
    [b for b in d.findChildren(QPushButton) if b.text() == "Edit..."][0].click()
    box = d.words_box
    assert box.text.toPlainText() == LIST.strip()
    box.text.setPlainText("MEPS\n\n  Peppol  \n")
    box.accept()
    assert words.load() == ["MEPS", "Peppol"] and d.words_count.text() == "2"
    d.reject()


def test_while_recording_the_speech_model_is_told_the_words():
    from localrecorder import live, words
    words.save(LIST)
    told = {}

    class Model:
        def transcribe(self, clip, **kw):
            told.update(kw)
            return [], None
    live.recognizer(Model(), "large-v3", "Me", "no")([0.0] * 16000, 0)
    assert "Niklas Öjebrandt" in told["initial_prompt"]


def test_the_summary_is_told_how_the_words_are_spelled():
    from localrecorder import notes, transcript, words
    words.save(LIST)
    asked = []

    def ask(system, user, max_tokens, schema=None):
        asked.append(system)
        return '{"topics":[],"todos":[],"waiting":[],"summary":"Om MEPS."}'
    segs = [transcript.Segment(0.0, 2.0, "Me", "vi snakket om meps")]
    notes.analyse(segs, ask)
    assert "Niklas Öjebrandt" in asked[0]
