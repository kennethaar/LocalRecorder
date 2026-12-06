"""Search finds lines that mean the same as the words typed, not only the same words: "doctor"
finds "four emails from the hospital". They come after the exact matches, under Similar."""
import os

import numpy as np
import pytest

from localrecorder import meaning, states, transcript

# A stand-in for the model: words in the same group point the same way.
GROUPS = [{"beach", "shore", "coast", "sea"}, {"doctor", "hospital", "nurse"}, {"money", "pay", "paid", "invoice"}]


class FakeModel:
    def embed(self, texts):
        out = []
        for t in texts:
            v = np.full(len(GROUPS) + 1, 0.05, np.float32)
            words = set(t.lower().replace(".", "").replace(",", "").split())
            for k, g in enumerate(GROUPS):
                v[k] += len(words & g)
            v[-1] += 0.2 + (len(t) % 7) / 50    # some spread, as real lines have
            out.append(v / np.linalg.norm(v))
        return np.array(out)


FILLER = ["We should look at the plan for next week then.", "I think that is a good idea for all of us.",
          "Can you share your screen with the others now?", "Let us go through the list one item at a time.",
          "That works for me, thanks a lot for asking."]


def meeting(folder, name, lines):
    wav = folder / (name + ".wav")
    wav.write_bytes(b"")
    tsv = folder / "t.tsv"
    tsv.write_text("".join("%d.0\t%d.5\tOthers\t%s\n" % (i * 3, i * 3 + 2, t) for i, t in enumerate(lines)), encoding="utf-8")
    transcript.write(wav, tsv)
    return wav


@pytest.fixture
def folder(tmp_path):
    old = meeting(tmp_path, "2026-11-20 100000 - Planning - 11111111",
                  FILLER * 4 + ["We could rent a cabin down by the shore in June."] + FILLER * 4)
    new = meeting(tmp_path, "2026-12-03 182600 - Weekly - 3EB1B383",
                  FILLER * 4 + ["I just got four emails from the hospital today.", "Yes.", "Book the beach house please."] + FILLER * 4)
    return tmp_path, old, new


def similar(folder, query):
    m = FakeModel()
    for srt in meaning.missing(folder):
        meaning.build_index(m, srt)
    exact = {h.wav: {i for i, _ in h.lines} for h in transcript.search_folder(folder, query)}
    return meaning.similar(m, folder, query, exact)


def test_a_word_finds_lines_that_mean_the_same(folder):
    path, old, new = folder
    hits = similar(path, "doctor")
    assert [(h.wav, [s.text for _, s in h.lines]) for h in hits] == [(new, ["I just got four emails from the hospital today."])]


def test_exact_matches_are_not_repeated_under_similar(folder):
    path, old, new = folder
    hits = similar(path, "beach")
    texts = [s.text for h in hits for _, s in h.lines]
    assert "Book the beach house please." not in texts                 # an exact match: listed above
    assert "We could rent a cabin down by the shore in June." in texts
    assert [h.wav for h in hits] == [old]


def test_a_line_is_found_even_when_its_neighbours_are_about_something_else(tmp_path):
    # "Claude is crazy expensive" was missed for "very expensive": the talk around it was not.
    talk = "The doctor and the nurse at the hospital said the doctor was busy."
    wav = meeting(tmp_path, "2026-12-03 182600 - Weekly - 3EB1B383",
                  FILLER * 4 + [talk, "I mean, we paid that invoice, right?", talk] + FILLER * 4)
    hits = similar(tmp_path, "money")
    assert [(h.wav, [s.text for _, s in h.lines]) for h in hits] == [(wav, ["I mean, we paid that invoice, right?"])]


def test_nothing_similar_shows_nothing(folder):
    assert similar(folder[0], "zebra") == []


def test_a_new_transcript_is_indexed_once(folder):
    path, _, new = folder
    m = FakeModel()
    for srt in meaning.missing(path):
        meaning.build_index(m, srt)
    assert meaning.missing(path) == []
    os.utime(new.with_suffix(".srt"), (1, 1))                           # rewritten: index again
    assert meaning.missing(path) == [new.with_suffix(".srt")]


def test_summary_counts_similar_lines():
    assert states.search_summary("budget", 3, 2, 4) == "3 lines in 2 meetings, and 4 that may be about it"
    assert states.search_summary("doctor", 0, 0, 1) == "1 line that may be about it"
    assert states.search_summary("doctor", 0, 0, 2) == "2 lines that may be about it"
    assert states.search_summary("zebra", 0, 0, 0) == "No transcript has all of these words."
    assert states.search_summary("budget", 5, 3) == "5 lines in 3 meetings"


@pytest.mark.skipif(not os.environ.get("LOCALRECORDER_LIVE"), reason="downloads the meaning model")
def test_the_real_model_links_doctor_to_hospital(folder):
    path, _, new = folder
    m = meaning.Model()
    for srt in meaning.missing(path):
        meaning.build_index(m, srt)
    hits = meaning.similar(m, path, "doctor", {})
    assert "I just got four emails from the hospital today." in [s.text for h in hits for _, s in h.lines]


def test_the_search_window_lists_similar_lines_under_their_own_heading(folder, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QLabel
    from localrecorder.windows import RecordingsWindow
    app = QApplication.instance() or QApplication([])
    path, old, new = folder
    monkeypatch.setattr(meaning, "shared_model", lambda: FakeModel())

    def similar(folder, q, exact, done):   # the engine's search, at once, for the test
        meaning.index_folder(folder)
        done(meaning.similar(meaning.shared_model(), folder, q, exact))
    w = RecordingsWindow(path, similar=similar)
    w.box.setText("beach")
    w.search()
    while w.busy:   # the folder is read on a thread
        app.processEvents()
    texts = [l.text() for l in w.scroll.widget().findChildren(QLabel)]
    heading = texts.index("Similar")
    assert any("beach" in t for t in texts[:heading])                 # the exact match first
    assert any("down by the shore" in t for t in texts[heading:])     # then the similar line
    assert w.summary.text() == "1 line in 1 meeting, and 1 that may be about it"
    w.close()


def test_exit_does_not_wait_for_a_transcript_being_indexed(tmp_path, monkeypatch):
    import threading
    import time
    monkeypatch.setattr(meaning, "_stopping", threading.Event())
    monkeypatch.setattr(meaning, "_pool", None)

    class SlowModel(FakeModel):
        def embed(self, texts):
            time.sleep(0.05)
            return super().embed(texts)
    monkeypatch.setattr(meaning, "shared_model", SlowModel)
    meeting(tmp_path, "2026-12-03 182600 - Long - 3EB1B383", FILLER * 400)    # a long call: seconds to index
    job = meaning.submit(lambda: meaning.index_folder(tmp_path))
    time.sleep(0.3)
    t = time.monotonic()
    meaning.stop()
    with pytest.raises(meaning.Stopped):
        job.result(timeout=5)
    assert time.monotonic() - t < 1
    assert len(meaning.missing(tmp_path)) == 1                         # nothing half-made: indexed at the next start
