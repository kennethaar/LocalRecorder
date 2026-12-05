"""Recording names, the WAV contract, recovery, transcripts and the transcribe line."""
import datetime
import struct
import wave as pywave

from localrecorder import naming, transcript, wav
from localrecorder.settings import Settings
from localrecorder.txqueue import Queue


# ---------------------------------------------------------------- names
def test_new_recording_name_matches_the_windows_app(tmp_path):
    p = naming.new_recording(tmp_path, "Weekly: sync / plan?", datetime.datetime(2026, 12, 2, 9, 5, 7))
    assert p.parent == tmp_path
    assert p.name.startswith("2026-12-02 090507 - Weekly sync plan - ")
    assert p.name.endswith(".partial.wav")
    assert len(p.name.split(" - ")[-1]) == len("ABCDEF12.partial.wav")


def test_untitled_is_recording():
    assert naming.clean_title("  ..  ") == "Recording"
    assert len(naming.clean_title("x" * 200)) == 60


def test_final_names():
    p = naming.new_recording("/r", "A")
    assert naming.final_path(p, "Saved").name.endswith(" - A - " + p.name.split(" - ")[-1].replace(".partial", ""))
    assert naming.final_path(p, "Incomplete").name.endswith(" - Incomplete.wav")
    assert naming.final_path(p, "Recovered").name.endswith(" - Recovered incomplete.wav")
    assert naming.is_incomplete(naming.final_path(p, "Recovered"))


def test_title_and_time_for_the_window():
    name, when = naming.recording_title("/r/2026-12-02 090507 - Budget - ABCDEF12 - Incomplete.wav")
    assert name == "Budget"
    assert when == "Wednesday 2 December 2026, 09:05"
    assert naming.recording_title("/r/something else.wav") == ("something else", "")


def test_rename_moves_transcripts_and_never_overwrites(tmp_path):
    a = tmp_path / "2026-12-02 090507 - Recording - ABCDEF12.wav"
    a.write_bytes(b"x")
    a.with_suffix(".txt").write_text("t")
    new = naming.rename_recording(a, "Budget")
    assert new.name == "2026-12-02 090507 - Budget - ABCDEF12.wav"
    assert new.with_suffix(".txt").read_text() == "t" and not a.exists()
    b = tmp_path / "2026-12-02 100000 - Other - 12345678.wav"
    b.write_bytes(b"y")
    (tmp_path / "2026-12-02 100000 - Budget - 12345678.wav").write_bytes(b"z")
    assert naming.rename_recording(b, "Budget") is None
    assert b.read_bytes() == b"y"


# ---------------------------------------------------------------- the WAV contract
def test_writer_makes_a_standard_stereo_wav(tmp_path):
    p = tmp_path / "a.partial.wav"
    w = wav.Writer(p)
    frames = struct.pack("<hh", 1000, -1000) * 48000
    w.write(frames)
    w.close()
    with pywave.open(str(p)) as r:
        assert (r.getnchannels(), r.getsampwidth(), r.getframerate(), r.getnframes()) == (2, 2, 48000, 48000)
        left, right = struct.unpack("<hh", r.readframes(1))
    assert (left, right) == (1000, -1000)


def test_writer_never_overwrites(tmp_path):
    p = tmp_path / "a.partial.wav"
    p.write_bytes(b"keep")
    try:
        wav.Writer(p)
        assert False, "overwrote a file"
    except FileExistsError:
        pass
    assert p.read_bytes() == b"keep"


def test_recover_patches_sizes_after_a_crash(tmp_path):
    p = tmp_path / "a.partial.wav"
    w = wav.Writer(p)
    w.write(b"\x01\x00\x02\x00" * 1000)
    w.checkpoint()
    w.write(b"\x01\x00\x02\x00" * 500 + b"\x09")   # after the last checkpoint, half a frame
    w.f.close()                                     # a crash: no close() header
    assert wav.check(p)[1] == 4000
    assert wav.recover(p)
    with pywave.open(str(p)) as r:
        assert r.getnframes() == 1500


def test_recover_leaves_other_files_alone(tmp_path):
    p = tmp_path / "x.partial.wav"
    p.write_bytes(b"not a wav at all, keep me")
    assert not wav.recover(p)
    assert p.read_bytes() == b"not a wav at all, keep me"


# ---------------------------------------------------------------- transcripts
ROWS = [
    "0.000\t2.000\tOthers\tHello there.",
    "2.500\t3.000\tOthers\tHow are you?",
    "6.000\t7.000\tOthers\tStill there?",
    "3.100\t4.000\tMe\tFine, thanks.",
]


def test_text_groups_turns_and_breaks_on_pauses():
    t = transcript.text(transcript.parse_rows(ROWS))
    assert t == ("[00:00:00] Others: Hello there. How are you?\n\n"
                 "[00:00:03] Me: Fine, thanks.\n\n"
                 "[00:00:06] Others: Still there?\n")


def test_no_speech():
    assert transcript.text([]) == "No speech was found in this recording.\n"


def test_subtitles():
    s = transcript.subtitles(transcript.parse_rows(ROWS[:1]))
    assert s == "1\n00:00:00,000 --> 00:00:02,000\nOthers: Hello there.\n"


def test_write_puts_txt_and_srt_beside_the_recording(tmp_path):
    w = tmp_path / "2026-12-02 090507 - A - ABCDEF12.wav"
    tsv = tmp_path / "t.tsv"
    tsv.write_text("\n".join(ROWS) + "\n", encoding="utf-8")
    txt = transcript.write(w, tsv)
    assert txt == w.with_suffix(".txt") and txt.read_text().startswith("[00:00:00] Others:")
    assert w.with_suffix(".srt").exists()


# ---------------------------------------------------------------- queue and settings
def test_one_at_a_time_and_the_line_survives_a_restart(tmp_path):
    a, b, c = (tmp_path / n for n in "abc")
    for f in (a, b, c):
        f.write_text("")
    q = Queue(tmp_path / "q.json")
    assert q.place(str(a), "", busy=False) == 0           # starts now
    assert q.place(str(a), str(a), busy=True) == 0         # the one running
    assert q.place(str(b), str(a), busy=True) == 1
    assert q.place(str(c), str(a), busy=True) == 2
    assert q.place(str(b), str(a), busy=True) == 1         # not twice
    q.save(str(a), busy=True)
    c.unlink()                                             # left its folder
    q2 = Queue(tmp_path / "q.json")
    q2.load()
    assert q2.waiting == [str(a), str(b)]
    assert q2.remove(str(b)) and q2.next() == str(a) and q2.next() is None


def test_settings_round_trip_and_defaults(private_home):
    s = Settings.load()
    assert s.model == "large-v3-turbo" and not s.only_me and s.folder
    s.only_me, s.microphone, s.microphone_name = True, "mic-1", "Headset"
    s.save()
    t = Settings.load()
    assert (t.only_me, t.microphone, t.microphone_name) == (True, "mic-1", "Headset")


# ---------------------------------------------------------------- reading a recording for the transcriber
def test_reader_gives_16khz_channels_and_filters_what_whisper_cannot_use(tmp_path):
    import numpy as np
    from localrecorder.transcribe import read_channels
    p = tmp_path / "t.wav"
    t = np.arange(48000 * 70) / 48000                     # over a minute: crosses a block edge
    left = 0.5 * np.sin(2 * np.pi * 1000 * t)             # speech band: kept
    right = 0.5 * np.sin(2 * np.pi * 10000 * t)           # above 8 kHz: would alias, must go
    pcm = (np.stack([left, right], 1) * 32767).astype("<i2")
    with pywave.open(str(p), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(pcm.tobytes())
    l, r = read_channels(p)
    assert abs(len(l) - 16000 * 70) < 200 and len(l) == len(r)
    edge = l[16000 * 59:16000 * 61]
    assert 0.48 < np.abs(edge).max() < 0.52                # no click at the block edge
    assert np.abs(r[1000:-1000]).max() < 0.01


def test_tray_toast_is_shown_once_and_remembered(private_home):
    s = Settings.load()
    assert not s.told_tray
    s.told_tray = True
    s.save()
    assert Settings.load().told_tray


def test_the_notes_format_is_email_until_another_is_chosen(private_home):
    assert Settings.load().notes_format == "Email"
    s = Settings.load()
    s.notes_format = "Logseq"
    s.save()
    assert Settings.load().notes_format == "Logseq"
