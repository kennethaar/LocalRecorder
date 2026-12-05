"""The transcript player: click a line to hear the call from there; the playing line follows."""
import struct
import threading
import time
import wave as pywave

import numpy as np

from localrecorder import transcript
from localrecorder.player import Player

ROWS = [
    "0.660\t4.280\tOthers\tHi, thanks for joining.",
    "6.100\t9.960\tMe\tYes, I will send it.",
    "12.720\t15.580\tOthers\tGreat.",
]


def test_the_srt_gives_back_every_line_with_its_time_and_speaker():
    segs = transcript.parse_rows(ROWS)
    back = transcript.parse_srt(transcript.subtitles(segs))
    assert [(round(s.start, 2), round(s.end, 2), s.speaker, s.text) for s in back] == \
        [(0.66, 4.28, "Others", "Hi, thanks for joining."), (6.1, 9.96, "Me", "Yes, I will send it."),
         (12.72, 15.58, "Others", "Great.")]


def test_a_speaker_name_with_a_colon_in_the_text_survives():
    back = transcript.parse_srt("1\n00:00:01,000 --> 00:00:02,000\nMe: Time: 10:30 works\n")
    assert (back[0].speaker, back[0].text) == ("Me", "Time: 10:30 works")


def test_the_playing_line_is_the_last_one_that_started():
    segs = transcript.parse_rows(ROWS)
    assert transcript.line_at(segs, 0.0) == 0          # before the first word: the first line
    assert transcript.line_at(segs, 5.0) == 0          # in a pause: the line before stays lit
    assert transcript.line_at(segs, 6.1) == 1
    assert transcript.line_at(segs, 99) == 2
    assert transcript.line_at([], 3) == -1


def make_wav(path, seconds=3):
    """Left = Others: 0.25 * second number; right = Me: 0.125. So each second is recognisable."""
    frames = bytearray()
    for s in range(seconds):
        frames += struct.pack("<hh", int(0.25 * (s + 1) * 32767 / 4), int(0.125 * 32767)) * 48000
    with pywave.open(str(path), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(bytes(frames))


class FakeOut:
    """Stands in for the speakers: keeps what is played, at real-time pace."""

    def __init__(self):
        self.got = []

    def play(self, block):
        self.got.append(block.copy())
        time.sleep(len(block) / 48000)


def test_play_from_a_line_plays_both_sides_from_that_second(tmp_path):
    p = tmp_path / "r.wav"
    make_wav(p)
    out = FakeOut()
    pl = Player(p, output=lambda: out)
    assert abs(pl.duration - 3.0) < 0.001
    pl.play(1.0)
    begin = time.monotonic()   # its thread may start late while the whole suite runs
    while not out.got and time.monotonic() - begin < 5:
        time.sleep(0.01)
    time.sleep(0.3)
    pl.pause()
    first = out.got[0]
    assert first.shape[1] == 2                                   # stereo out
    # Second 2: Others 0.125, Me 0.125 → both heard, each at its evened-out level, in both ears.
    want = 0.125 * pl.gains[0] + 0.125 * pl.gains[1]
    assert abs(first[0, 0] - want) < 0.002 and abs(first[0, 1] - want) < 0.002
    assert 1.1 < pl.position < 1.6
    assert not pl.playing


def test_playing_to_the_end_stops_by_itself(tmp_path):
    p = tmp_path / "r.wav"
    make_wav(p, 1)
    pl = Player(p, output=lambda: FakeOut())
    pl.play(0.7)
    deadline = time.time() + 3
    while pl.playing and time.time() < deadline:
        time.sleep(0.05)
    assert not pl.playing and abs(pl.position - 1.0) < 0.05


def test_play_while_playing_jumps(tmp_path):
    p = tmp_path / "r.wav"
    make_wav(p)
    out = FakeOut()
    pl = Player(p, output=lambda: out)
    pl.play(0.0)
    time.sleep(0.2)
    pl.play(2.0)
    time.sleep(0.2)
    pl.pause()
    assert pl.position >= 2.0
    assert threading.active_count() < 10    # no thread left behind per jump


def test_seek_while_paused_moves_without_playing(tmp_path):
    p = tmp_path / "r.wav"
    make_wav(p)
    pl = Player(p, output=lambda: FakeOut())
    pl.seek(2.5)
    assert pl.position == 2.5 and not pl.playing


def test_a_recording_can_be_renamed_the_moment_its_transcript_opens(tmp_path):
    """Windows will not rename a file that is open; the player reads it while it measures and
    while it plays, so it lets go first."""
    p = tmp_path / "r.wav"
    with pywave.open(str(p), "wb") as w:      # two minutes: long enough to still be measuring
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(bytes(4 * 48000 * 120))
    pl = Player(p, output=lambda: FakeOut())
    pl.play(1.0)
    pl.let_go()
    p.rename(tmp_path / "renamed.wav")
    assert not pl.playing


# ---------------------------------------------------------------- search in the transcript
SEARCH_ROWS = [
    "0.0\t3.0\tOthers\tCan you send the budget report by Friday?",
    "4.0\t6.0\tMe\tYes, the budget, report on Thursday.",
    "7.0\t9.0\tOthers\tGreat. Budgets are hard.",
    "10.0\t12.0\tMe\tSå bra, vi ses på BLÅBÆR-møtet.",
]


def test_every_word_must_be_in_the_line_in_any_order_and_case():
    segs = transcript.parse_rows(SEARCH_ROWS)
    assert transcript.find(segs, "budget report") == [0, 1]      # punctuation between is fine
    assert transcript.find(segs, "REPORT budget") == [0, 1]
    assert transcript.find(segs, "budget") == [0, 1, 2]          # part of a word counts too
    assert transcript.find(segs, "blåbær") == [3]                # Norwegian letters, any case
    assert transcript.find(segs, "budget meeting") == []
    assert transcript.find(segs, "   ") == []


def test_matches_are_marked_and_the_rest_is_plain_text():
    m = transcript.mark("Yes, the budget, report <b>", "report budget")
    assert m == "Yes, the <mark>budget</mark>, <mark>report</mark> &lt;b&gt;"
    assert transcript.mark("BLÅBÆR-møtet", "blåbær") == "<mark>BLÅBÆR</mark>-møtet"


def test_match_count_text():
    from localrecorder import states
    assert states.match_count(-1, 0, "") == ""
    assert states.match_count(-1, 0, "xyz") == "No match"
    assert states.match_count(1, 3, "budget") == "2 of 3"


def test_searching_all_meetings_groups_hits_by_meeting_newest_first(tmp_path):
    def meeting(name, rows):
        wav = tmp_path / (name + ".wav")
        wav.write_bytes(b"")
        transcript.write(wav, _tsv(tmp_path, rows))
        return wav

    def _tsv(d, rows):
        p = d / "t.tsv"
        p.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return p

    old = meeting("2026-11-26 101500 - Recording - 11111111", ["195.0\t197.0\tOthers\tBudget report template."])
    new = meeting("2026-12-02 093000 - Budget sync - ABCDEF12", SEARCH_ROWS)
    meeting("2026-12-01 120000 - Lunch - 22222222", ["1.0\t2.0\tMe\tNothing here."])
    (tmp_path / "2026-11-20 090000 - No transcript - 33333333.wav").write_bytes(b"")

    hits = transcript.search_folder(tmp_path, "budget report")
    assert [(h.wav, [i for i, _ in h.lines]) for h in hits] == [(new, [0, 1]), (old, [0])]
    assert hits[0].lines[1][1].text == "Yes, the budget, report on Thursday."
    assert transcript.search_folder(tmp_path, "") == []


def test_a_loud_me_and_quiet_others_play_about_equally_loud(tmp_path):
    """The microphone is often much louder than the call: each side is evened out on playback.
    The recording itself is not changed."""
    rate = 48000
    t = np.arange(rate * 2) / rate
    tone = np.sin(2 * np.pi * 300 * t)
    left = np.concatenate([np.zeros_like(tone), 0.03 * tone])     # Others, quiet, in seconds 2-4
    right = np.concatenate([0.6 * tone, np.zeros_like(tone)])     # Me, loud, in seconds 0-2
    p = tmp_path / "r.wav"
    with pywave.open(str(p), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes((np.stack([left, right], 1) * 32767).astype("<i2").tobytes())
    before = p.read_bytes()

    def level(start):
        out = FakeOut()
        pl = Player(p, output=lambda: out)
        pl.play(start)
        time.sleep(0.4)
        pl.pause()
        x = np.concatenate(out.got)[:, 0]
        return float(np.sqrt(np.mean(np.square(x))))

    me, others = level(0.5), level(2.5)
    assert 10 ** (-3 / 20) < me / others < 10 ** (3 / 20)        # within 3 dB, not 26 dB apart
    assert 0.03 < me < 0.5                                         # a normal level, not silent or clipped
    assert p.read_bytes() == before
