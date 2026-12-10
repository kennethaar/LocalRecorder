"""Writing down while the recording runs (live.py), and the transcriber going on from there."""
import json
from pathlib import Path

import numpy as np
import pytest

from localrecorder import live, transcribe, wav

SR = transcribe.SAMPLE_RATE


def write_wav(path, left, right):
    """A finished recording from two 48 kHz float sides."""
    w = wav.Writer(path)
    pcm = (np.stack([left, right], 1) * 32767).astype("<i2")
    w.write(pcm.tobytes())
    w.close()


def tone(seconds, at, length, rate=wav.RATE):
    x = np.zeros(int(seconds * rate), np.float32)
    a, b = int(at * rate), int((at + length) * rate)
    x[a:b] = 0.3 * np.sin(np.arange(b - a) * 2 * np.pi * 300 / rate)
    return x


def loud_spans(channel):
    """A stand-in for the speech finder: every stretch with sound, as sample positions."""
    step = SR // 100                                     # 10 ms blocks, so a wave's zero crossings do not cut it
    n = len(channel) // step
    on = np.abs(channel[:n * step]).reshape(n, step).max(1) > 0.01
    edges = np.flatnonzero(np.diff(on.astype(np.int8))) + 1
    bounds = np.concatenate([[0], edges, [n]])
    return [(int(a) * step, int(b) * step) for a, b in zip(bounds[:-1], bounds[1:]) if on[a]]


def test_reading_as_it_grows_gives_the_same_sound_as_reading_it_after(tmp_path):
    """The point where the live work stopped must mean the same sample to the transcriber."""
    left, right = tone(7, 1, 2), tone(7, 4, 2)
    path = tmp_path / "a.partial.wav"
    w = wav.Writer(path)
    pcm = (np.stack([left, right], 1) * 32767).astype("<i2")
    reader, got = live.Reader(path), []
    for i in range(0, len(pcm), 13_333):       # odd-sized pieces, as the capture writes them
        w.write(pcm[i:i + 13_333].tobytes())
        w.checkpoint()
        got.append(reader.read())
    w.close()
    got.append(reader.read())
    l, r = transcribe.read_channels(path)
    both = np.concatenate(got)
    assert np.array_equal(both[:, 0], l) and np.array_equal(both[:, 1], r)


def test_only_finished_speech_is_written_down(tmp_path):
    """Speech still going on at the end of what was recorded waits for the next round."""
    side = live.Side("Me", tmp_path / "me.tsv", "en", "m")
    audio = np.zeros(10 * SR, np.float32)
    for at in (1, 5, 9.5):                      # the last one still talking
        audio[int(at * SR):int((at + 1.5 if at < 9 else at + 0.5) * SR)] = 0.3
    side.add(audio)
    heard = []
    side.step(loud_spans, lambda clip, start: heard.append(start) or ["%.3f\t%.3f\tMe\tword" % (start, start + 1)])
    assert heard == [1.0, 5.0]
    lang, model, until, rows = live.read_part(tmp_path / "me.tsv")
    assert (lang, model, len(rows)) == ("en", "m", 2)
    assert 6.5 * SR <= until <= 9.5 * SR


def test_a_recording_written_down_during_the_call_needs_no_second_pass(tmp_path, monkeypatch):
    rec = tmp_path / "call.wav"
    write_wav(rec, tone(6, 1, 1), tone(6, 3, 1))
    parts = live.part_paths(rec, tmp_path)
    live.write_part(parts["Others"], "en", transcribe.ENGLISH_MODEL, 5 * SR, ["1.000\t2.000\tOthers\tHello there."])
    live.write_part(parts["Me"], "en", transcribe.ENGLISH_MODEL, 5 * SR, ["3.000\t4.000\tMe\tHi, good morning."])

    def no_model(*_):
        raise AssertionError("loaded a speech model")
    monkeypatch.setattr(transcribe, "load_model", no_model)
    out = tmp_path / "out.tsv"
    transcribe.main(str(rec), str(out), work_dir=tmp_path)
    assert out.read_text().splitlines() == ["1.000\t2.000\tOthers\tHello there.", "3.000\t4.000\tMe\tHi, good morning."]
    assert not any(p.exists() for p in parts.values())


def test_the_rest_after_the_live_part_is_written_down_in_place(tmp_path, monkeypatch):
    rec = tmp_path / "call.wav"
    write_wav(rec, tone(8, 1, 1) + tone(8, 6, 1), np.zeros(8 * wav.RATE, np.float32))
    parts = live.part_paths(rec, tmp_path)
    live.write_part(parts["Others"], "en", transcribe.ENGLISH_MODEL, 4 * SR, ["1.000\t2.000\tOthers\tFirst."])

    class Fake:
        def recognize(self, clips):
            return [type("R", (), {"tokens": [" Second."], "timestamps": [0.0]}) for _ in clips]
    monkeypatch.setattr(transcribe, "load_model", lambda name, threads: Fake())
    monkeypatch.setattr(transcribe, "speech_stretches", loud_spans)
    out = tmp_path / "out.tsv"
    transcribe.main(str(rec), str(out), work_dir=tmp_path)
    rows = [r.split("\t") for r in out.read_text().splitlines()]
    assert [r[3] for r in rows] == ["First.", "Second."]
    assert abs(float(rows[1][0]) - 6.0) < 0.05     # its time counts from the start of the call


def test_a_live_part_from_another_model_is_not_used(tmp_path):
    rec = tmp_path / "call.wav"
    write_wav(rec, tone(3, 1, 1), np.zeros(3 * wav.RATE, np.float32))
    parts = live.part_paths(rec, tmp_path)
    live.write_part(parts["Others"], "no", transcribe.FULL_MODEL, 2 * SR, ["1.000\t2.000\tOthers\tHei."])
    assert live.usable(parts["Others"], transcribe.ENGLISH_MODEL, 3 * SR) is None
    assert live.usable(parts["Others"], transcribe.FULL_MODEL, 3 * SR)[0] == 2 * SR
    assert live.usable(parts["Others"], transcribe.FULL_MODEL, 1 * SR) is None   # longer than the file


def test_the_live_work_follows_the_recording_to_its_saved_name(tmp_path):
    partial, final = tmp_path / "x.partial.wav", tmp_path / "Budget.wav"
    for p in live.part_paths(partial, tmp_path).values():
        live.write_part(p, "en", "m", SR, [])
    live.adopt(partial, final, tmp_path)
    assert all(p.exists() for p in live.part_paths(final, tmp_path).values())
    assert not any(p.exists() for p in live.part_paths(partial, tmp_path).values())


def test_one_core_for_each_side():
    assert live.THREADS_PER_SIDE == 1


def test_the_people_on_the_other_side_are_told_apart_in_the_transcript(tmp_path, monkeypatch):
    """After Stop, each voice on the Others side has its own name; its print is left beside the
    transcript for the app to keep beside the recording."""
    rec = tmp_path / "call.wav"
    write_wav(rec, tone(12, 1, 3) + tone(12, 8, 3) * 2, tone(12, 5, 1))
    parts = live.part_paths(rec, tmp_path)
    live.write_part(parts["Others"], "en", transcribe.ENGLISH_MODEL, 11 * SR,
                    ["1.000\t4.000\tOthers\tHello there.", "8.000\t11.000\tOthers\tAnd me."])
    live.write_part(parts["Me"], "en", transcribe.ENGLISH_MODEL, 11 * SR, ["5.000\t6.000\tMe\tHi."])

    class Loudness:   # a fake voiceprint: how loud it is says who it is
        def print_of(self, clip):
            return np.array([1.0, 0.0]) if np.abs(clip).max() < 0.4 else np.array([0.0, 1.0])
    monkeypatch.setattr(transcribe, "voice_model", lambda threads: Loudness())
    out = tmp_path / "out.tsv"
    transcribe.main(str(rec), str(out), work_dir=tmp_path)
    rows = sorted((r.split("\t") for r in out.read_text().splitlines()), key=lambda r: float(r[0]))   # by time, as the .txt
    assert [r[2] for r in rows] == ["Voice 1", "Me", "Voice 2"]
    assert set(json.loads(Path(str(out) + ".voices").read_text())) == {"Voice 1", "Voice 2"}
