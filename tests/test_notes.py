"""Notes: the summary, to-dos, waiting-fors and topics a language model finds in a transcript.
The model is faked here: what matters is what lands in the .notes file the user sees."""
import hashlib
import io
import json

import pytest

from localrecorder import naming, notes, transcript


def _segs(rows):
    return transcript.parse_rows(rows)


MEETING = _segs([
    "0.0\t3.0\tOthers\tOkay, let's start with the budget for next quarter.",
    "4.0\t6.5\tMe\tSure. I'm still waiting for the numbers from finance.",
    "7.0\t11.0\tOthers\tThe cloud bill went up again.",
    "12.0\t15.5\tMe\tIt adds up. I'll send you a breakdown by Friday.",
    "17.0\t20.0\tOthers\tGreat, then we decide next week.",
])


class FakeModel:
    """Answers the piece prompt with `reply`; yes/no checks with `check`; the whole-meeting
    summary with 'All of it.'. Keeps every prompt it got."""

    def __init__(self, reply, check="yes"):
        self.reply, self.check, self.asked = reply, check, []

    def __call__(self, system, user, max_tokens, schema=None):
        self.asked.append((system, user))
        if system == notes.CHECK:
            return self.check
        if system == notes.JOIN:
            return "All of it."
        return self.reply if isinstance(self.reply, str) else self.reply.pop(0)


def _reply(**kw):
    d = {"topics": [], "todos": [], "waiting": [], "summary": "Budget talk."}
    d.update(kw)
    return json.dumps(d)


def test_a_promise_in_the_transcript_becomes_a_todo_at_its_line_said_by_who_said_it():
    # The model says Others, but the quoted words were said by Me: the transcript decides.
    model = FakeModel(_reply(todos=[["00:00:12", "I'll send you a breakdown by Friday", "send a breakdown by Friday"]]))
    n = notes.analyse(MEETING, model)
    assert n["todos"] == [{"at": 12.0, "who": "Me", "text": "send a breakdown by Friday", "done": False}]


def test_a_promise_the_model_rewords_is_still_found_at_its_line():
    model = FakeModel(_reply(todos=[["00:00:12", "Breakdown going out Friday", "send a breakdown by Friday"]]))
    assert [t["at"] for t in notes.analyse(MEETING, model)["todos"]] == [12.0]


def test_an_item_whose_words_are_not_in_the_transcript_is_left_out():
    model = FakeModel(_reply(todos=[["00:00:07", "we will migrate everything to Mars", "migrate to Mars"]]))
    assert notes.analyse(MEETING, model)["todos"] == []


def test_an_item_the_check_says_no_to_is_left_out():
    model = FakeModel(_reply(todos=[["00:00:07", "The cloud bill went up again", "lower the cloud bill"]]), check="no")
    assert notes.analyse(MEETING, model)["todos"] == []


def test_waiting_fors_and_topics_land_at_their_lines():
    model = FakeModel(_reply(waiting=[["00:00:04", "still waiting for the numbers from finance", "numbers from finance"]],
                             topics=[["00:00:00", "Budget for next quarter"], ["00:00:07", "The cloud bill"]]))
    n = notes.analyse(MEETING, model)
    assert n["waiting"] == [{"at": 4.0, "who": "Me", "text": "numbers from finance", "done": False}]
    assert n["topics"] == [{"at": 0.0, "title": "Budget for next quarter"}, {"at": 7.0, "title": "The cloud bill"}]


def test_a_short_meeting_keeps_its_one_summary():
    n = notes.analyse(MEETING, FakeModel(_reply(summary="The cloud bill went up.")))
    assert n["summary"] == "The cloud bill went up."


def test_a_long_meeting_is_read_in_pieces_and_summed_up_once():
    words = " ".join(["word"] * 100)
    long = _segs(["%d.0\t%d.5\tOthers\t%s" % (i * 30, i * 30 + 20, words) for i in range(40)])   # 4,000 words
    model = FakeModel(_reply())
    seen = []
    n = notes.analyse(long, model, progress=lambda part, parts: seen.append((part, parts)))
    pieces = [u for s, u in model.asked if s == notes.PIECE]
    assert len(pieces) == 3
    assert n["summary"] == "All of it."
    assert seen[-1] == (3, 3)


def test_a_piece_the_model_garbles_is_skipped_and_the_rest_kept():
    words = " ".join(["word"] * 100)
    long = _segs(["%d.0\t%d.5\tOthers\t%s" % (i * 30, i * 30 + 20, words) for i in range(20)])
    model = FakeModel(["not json at all", _reply(topics=[["00:07:30", "Second half"]], summary="Second half.")])
    n = notes.analyse(long, model)
    assert [t["title"] for t in n["topics"]] == ["Second half"]


def test_notes_are_kept_beside_the_recording_and_a_tick_is_remembered(tmp_path):
    rec = tmp_path / "2026-12-03 140000 - Budget - ABCDEF12.m4a"
    n = {"summary": "S", "topics": [], "waiting": [],
         "todos": [{"at": 12.0, "who": "Me", "text": "send a breakdown", "done": False}]}
    notes.write(rec, n)
    assert notes.path(rec).name == "2026-12-03 140000 - Budget - ABCDEF12.notes"
    notes.set_done(rec, "todos", 0, True)
    assert notes.read(rec)["todos"][0]["done"] is True


def test_no_notes_file_reads_as_none(tmp_path):
    assert notes.read(tmp_path / "x.wav") is None


def test_rename_moves_the_notes_too(tmp_path):
    a = tmp_path / "2026-12-02 090507 - Recording - ABCDEF12.wav"
    a.write_bytes(b"x")
    notes.write(a, {"summary": "S", "topics": [], "todos": [], "waiting": []})
    new = naming.rename_recording(a, "Budget")
    assert notes.read(new)["summary"] == "S"


def test_a_download_that_does_not_match_its_checksum_is_not_used(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, "LLAMA_DIR", tmp_path / "llama")
    monkeypatch.setattr(notes, "LLAMA_ASSET", ("llama.zip", hashlib.sha256(b"the real one").hexdigest()))
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"something else"))
    with pytest.raises(RuntimeError, match="did not match"):
        notes.get_llama()
    assert not any((tmp_path / "llama").rglob("llama-server*"))


COPIED = {"summary": "The cloud bill went up.", "topics": [{"at": 7.0, "title": "The cloud bill"}],
          "todos": [{"at": 12.0, "who": "Me", "text": "Send a breakdown", "done": True},
                    {"at": 14.0, "who": "Me", "text": "Ask Anna about licences", "done": False}],
          "waiting": [{"at": 4.0, "who": "Others", "text": "Numbers from finance", "done": False}]}


def test_copied_notes_read_as_an_email_by_default():
    assert notes.FORMATS[0] == "Email"
    assert notes.text("Budget · Wednesday", COPIED) == (
        "Here are the notes from the meeting Budget · Wednesday.\n\n"
        "The cloud bill went up.\n\n"
        "To do:\n- Send a breakdown (done)\n- Ask Anna about licences\n\n"
        "Waiting for:\n- Others: Numbers from finance\n\n"
        "Topics:\n- The cloud bill\n")


def test_copied_notes_for_grouptodo_are_journal_tasks():
    assert notes.text("Budget · Wednesday", COPIED, "GroupToDo") == (
        "- Meeting: Budget · Wednesday\n"
        "  - The cloud bill went up.\n"
        "  - DONE Send a breakdown\n"
        "  - TODO Ask Anna about licences\n"
        "  - WAIT Others: Numbers from finance\n"
        "  - Topics: The cloud bill\n")


def test_copied_notes_for_logseq_are_blocks_with_tasks():
    assert notes.text("Budget · Wednesday", COPIED, "Logseq") == (
        "- Meeting: Budget · Wednesday\n"
        "  - The cloud bill went up.\n"
        "  - DONE Send a breakdown\n"
        "  - TODO Ask Anna about licences\n"
        "  - WAITING Others: Numbers from finance\n"
        "  - Topics: The cloud bill\n")


def test_copied_notes_for_obsidian_are_markdown_with_checkboxes():
    assert notes.text("Budget · Wednesday", COPIED, "Obsidian") == (
        "## Budget · Wednesday\n\n"
        "The cloud bill went up.\n\n"
        "### To do\n- [x] Send a breakdown\n- [ ] Ask Anna about licences\n\n"
        "### Waiting for\n- [ ] Others: Numbers from finance\n\n"
        "### Topics\n- The cloud bill\n")
