"""After the transcript is written, the WAV becomes an M4A about 20 times smaller. Nothing else
changes for the user: it plays, it is found, renamed and transcribed again as before."""
import wave as pywave

import numpy as np
import pytest

from localrecorder import audio, naming, transcript

RATE = 48000


def make_call(path, seconds=6):
    """Others (left) a 300 Hz tone, Me (right) silent: the sides must stay apart."""
    t = np.arange(RATE * seconds) / RATE
    left = 0.3 * np.sin(2 * np.pi * 300 * t)
    with pywave.open(str(path), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes((np.stack([left, np.zeros_like(left)], 1) * 32767).astype("<i2").tobytes())
    return path


def test_shrink_writes_a_much_smaller_m4a_of_the_same_call_and_removes_the_wav(tmp_path):
    wav = make_call(tmp_path / "2026-12-03 182600 - Weekly - 3EB1B383.wav")
    size = wav.stat().st_size
    m4a = audio.shrink(wav)
    assert m4a == tmp_path / "2026-12-03 182600 - Weekly - 3EB1B383.m4a"
    assert not wav.exists() and not list(tmp_path.glob("*.tmp"))
    assert m4a.stat().st_size < size / 10
    src = audio.open_source(m4a)
    assert abs(src.frames / src.rate - 6) < 0.1
    x = src.read(2 * RATE, RATE)
    src.close()
    left, right = np.sqrt(np.mean(np.square(x), axis=0))
    assert abs(left - 0.3 / np.sqrt(2)) < 0.03 and right < 0.01


def test_shrink_never_overwrites(tmp_path):
    wav = make_call(tmp_path / "a.wav", 1)
    (tmp_path / "a.m4a").write_bytes(b"other")
    with pytest.raises(FileExistsError):
        audio.shrink(wav)
    assert wav.exists() and (tmp_path / "a.m4a").read_bytes() == b"other"


def test_playing_an_m4a_from_any_second(tmp_path):
    m4a = audio.shrink(make_call(tmp_path / "a.wav"))
    src = audio.open_source(m4a)
    later = src.read(4 * RATE, 4800)
    earlier = src.read(1 * RATE, 4800)        # back again: it seeks
    src.close()
    assert len(later) == len(earlier) == 4800
    assert np.abs(earlier[:, 0]).max() > 0.2


def test_the_transcriber_reads_an_m4a(tmp_path):
    from localrecorder.transcribe import SAMPLE_RATE, read_channels
    left, right = read_channels(audio.shrink(make_call(tmp_path / "a.wav")))
    assert abs(len(left) / SAMPLE_RATE - 6) < 0.1
    assert np.abs(left).max() > 0.2 and np.abs(right).max() < 0.02


def test_transcribing_an_m4a_again_reads_it_as_fast_as_a_wav(tmp_path):
    """A 105-minute call took longer to read than to write down. Ten minutes read in seconds."""
    import time
    from localrecorder.transcribe import read_channels
    m4a = audio.shrink(make_call(tmp_path / "a.wav", 600))
    t = time.time()
    left, _ = read_channels(m4a)
    assert abs(len(left) / 16000 - 600) < 0.5
    assert time.time() - t < 15


def test_an_m4a_is_listed_renamed_and_searched_like_a_wav(tmp_path):
    m4a = audio.shrink(make_call(tmp_path / "2026-12-03 182600 - Recording - 3EB1B383.wav", 1))
    tsv = tmp_path / "t.tsv"
    tsv.write_text("0.0\t1.0\tOthers\tThe budget report.\n", encoding="utf-8")
    transcript.write(m4a, tsv)
    assert naming.recent_recordings(tmp_path) == [m4a]
    assert [h.wav for h in transcript.search_folder(tmp_path, "budget")] == [m4a]
    new = naming.rename_recording(m4a, "Weekly sync")
    assert new == tmp_path / "2026-12-03 182600 - Weekly sync - 3EB1B383.m4a"
    assert naming.transcript_path(new, "txt").exists()
    assert naming.is_incomplete(tmp_path / "2026-12-03 182600 - R - 3EB1B383 - Incomplete.m4a")


def test_what_waits_to_be_shrunk(tmp_path):
    """A WAV with its transcript, not in use. Not one being made, still to transcribe, or open."""
    done = make_call(tmp_path / "2026-12-01 100000 - A - 11111111.wav", 1)
    naming.transcript_path(done, "txt").write_text("x", encoding="utf-8")
    open_now = make_call(tmp_path / "2026-12-01 110000 - B - 22222222.wav", 1)
    naming.transcript_path(open_now, "txt").write_text("x", encoding="utf-8")
    make_call(tmp_path / "2026-12-01 120000 - C - 33333333.wav", 1)            # no transcript yet
    (tmp_path / "2026-12-01 130000 - D - 44444444.partial.wav").write_bytes(b"")
    assert audio.waiting_to_shrink(tmp_path, in_use={str(open_now)}) == [done]


def test_a_recordings_length_is_read_from_its_header_without_decoding(tmp_path, monkeypatch):
    """Opening a transcript needs only the length; PyAV takes seconds to load on Windows."""
    wav = make_call(tmp_path / "a.wav", 3)
    assert audio.length(wav) == (RATE, 3 * RATE)
    m4a = audio.shrink(make_call(tmp_path / "b.wav", 5))
    src = audio.open_source(m4a)
    want = (src.rate, src.frames)
    src.close()
    monkeypatch.setattr(audio, "open_source", lambda p: pytest.fail("decoded"))
    assert audio.length(m4a) == want


def test_a_player_open_while_its_wav_is_shrunk_plays_the_m4a(tmp_path):
    """The player was opened while the shrink ran: once the WAV is gone, Play plays the M4A."""
    import json
    from types import SimpleNamespace
    from localrecorder import engine
    from localrecorder.app import App
    wav = make_call(tmp_path / "2026-12-06 011304 - Recording - 835D0B6A.wav")
    player = engine.RemotePlayer(wav, 1, lambda m: None)
    win = SimpleNamespace(wav=str(wav), player=player, set_title=lambda t: None)
    m4a = audio.shrink(wav)
    fake = SimpleNamespace(shrinking=object(), shrink_wav=str(wav), shrink_size=0, players={str(wav): win},
                           s=SimpleNamespace(latest=""), notice_wav="", shrink_next=lambda: None)
    App.shrink_finished(fake, 0, "", [json.dumps({"state": "Done", "path": str(m4a)})])
    sent = []
    player.send = sent.append
    player.play(1.0)
    assert sent[-1]["path"] == str(m4a) and win.wav == str(m4a)
    src = audio.open_source(sent[-1]["path"])
    assert np.abs(src.read(RATE, 4800)[:, 0]).max() > 0.2
    src.close()
