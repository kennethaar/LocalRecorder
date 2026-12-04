"""Reading, evening out and shrinking recordings.

A recording is made as a 16-bit stereo WAV, so a crash loses nothing (see wav.py). Once its
transcript is written it becomes an M4A (AAC), about 20 times smaller, and the WAV goes. Left is
Others, right is Me in both.

    python -m localrecorder.audio shrink <recording.wav>

prints one JSON line: {"state": "Done", "path": <the .m4a>} or {"state": "Error", "detail": ...}.
The M4A is checked before the WAV is removed: same length, and its end can be read.

M4A is read and written with PyAV, which faster-whisper already brings.
"""
import json
import os
import sys
import wave
from pathlib import Path

import numpy as np

EXTENSIONS = (".wav", ".m4a")
M4A_BITRATE = 64000      # stereo AAC; speech stays clear, 105 min is about 50 MB
TARGET_LEVEL = 0.1       # speech evened out to -20 dBFS
QUIET = 0.003            # below -50 dBFS is not speech
MAX_GAIN = 10.0


def is_recording(path) -> bool:
    """A finished recording: .wav or .m4a, not one being made."""
    name = Path(path).name.lower()
    return Path(name).suffix in EXTENSIONS and not name.endswith(".partial.wav")


class WavSource:
    def __init__(self, path):
        self._w = wave.open(str(path), "rb")
        if self._w.getsampwidth() != 2:
            self._w.close()
            raise ValueError("Not a 16-bit recording.")
        self.rate, self.channels, self.frames = self._w.getframerate(), self._w.getnchannels(), self._w.getnframes()

    def read(self, pos, count):
        """count frames from pos as float32 (n, 2); fewer at the end."""
        self._w.setpos(max(0, min(pos, self.frames)))
        x = np.frombuffer(self._w.readframes(count), "<i2").reshape(-1, self.channels).astype(np.float32) / 32768
        return np.repeat(x, 2, axis=1) if self.channels == 1 else x[:, :2]

    def close(self):
        self._w.close()


class AvSource:
    """An M4A, read in order from any frame: it seeks only when asked for a frame it has not
    just decoded, so playing from a line is quick and playing on is cheap."""

    def __init__(self, path):
        import av
        self._c = av.open(str(path))
        self._s = self._c.streams.audio[0]
        self.rate = self._s.codec_context.sample_rate
        seconds = float(self._s.duration * self._s.time_base) if self._s.duration else self._c.duration / 1e6
        self.frames = int(round(seconds * self.rate))
        self._buf, self._at, self._it = np.zeros((0, 2), np.float32), None, None
        self._new, self._new_len = [], 0   # frames decoded since the last read, joined once

    def _seek(self, pos):
        ts = int(pos / self.rate / self._s.time_base)
        self._c.seek(max(0, ts), stream=self._s, backward=True)
        self._it = self._c.decode(self._s)
        self._buf, self._at = np.zeros((0, 2), np.float32), None
        self._new, self._new_len = [], 0

    def _have(self):
        return len(self._buf) + self._new_len

    def _more(self):
        try:
            frame = next(self._it)
        except StopIteration:
            return False
        a = frame.to_ndarray()
        a = a.T if frame.format.is_planar else a.reshape(-1, len(frame.layout.channels))
        if a.dtype != np.float32:
            a = a.astype(np.float32) / 32768
        if a.shape[1] == 1:
            a = np.repeat(a, 2, axis=1)
        if self._at is None:
            self._at = int(round(float(frame.pts * frame.time_base) * self.rate)) if frame.pts is not None else 0
        # Kept apart and joined once per read: joining every 1024-sample frame onto the buffer
        # copied it thousands of times a minute, and a long call took longer to read than to
        # write down.
        self._new.append(a[:, :2])
        self._new_len += len(a)
        return True

    def read(self, pos, count):
        if self._at is None or pos < self._at or pos > self._at + self._have() + self.rate:
            self._seek(pos)
        while (self._at is None or self._at + self._have() < pos + count) and self._more():
            pass
        if self._new:
            self._buf = np.concatenate([self._buf, *self._new])
            self._new, self._new_len = [], 0
        if self._at is None:
            return np.zeros((0, 2), np.float32)
        if pos < self._at:   # the stream starts a little late: silence before it
            self._buf = np.concatenate([np.zeros((self._at - pos, 2), np.float32), self._buf])
            self._at = pos
        out = self._buf[pos - self._at: pos - self._at + count]
        self._buf, self._at = self._buf[pos - self._at + len(out):], pos + len(out)
        return out

    def close(self):
        self._c.close()


def open_source(path):
    return AvSource(path) if Path(path).suffix.lower() == ".m4a" else WavSource(path)


def side_gains(source, blocks=800, block_seconds=0.5):
    """How much to turn each side up or down so both speak at the same level: a loud microphone
    no longer drowns out a quiet call. Measured on blocks spread over the whole recording; a
    silent side is left as it is."""
    n = int(source.rate * block_seconds)
    count = max(1, min(blocks, source.frames // max(n, 1)))
    levels = []
    for pos in np.linspace(0, max(0, source.frames - n), count).astype(int):
        x = source.read(int(pos), n)
        if len(x):
            levels.append(np.sqrt(np.mean(np.square(x), axis=0)))
    gains = []
    for side in range(2):
        loud = np.array([lv[side] for lv in levels if lv[side] > QUIET])
        speech = float(np.percentile(loud, 90)) if len(loud) else 0.0
        gains.append(float(np.clip(TARGET_LEVEL / speech, 1 / MAX_GAIN, MAX_GAIN)) if speech else 1.0)
    return tuple(gains)


# ------------------------------------------------------------------ shrinking to M4A
def m4a_path(wav) -> Path:
    return Path(wav).with_suffix(".m4a")


def waiting_to_shrink(folder, in_use=()) -> list[Path]:
    """WAVs that have their transcript and are not in use (being transcribed, waiting for it,
    or open), oldest first. A WAV still to be transcribed stays a WAV until it is."""
    try:
        wavs = [p for p in Path(folder).glob("*.wav") if is_recording(p)]
    except OSError:
        return []
    return sorted((p for p in wavs if str(p) not in in_use and p.with_suffix(".txt").exists()), key=lambda p: p.name)


def shrink(wav) -> Path:
    """Writes the M4A beside the WAV, checks it, then removes the WAV. Returns the M4A. Never
    overwrites: an M4A already there stops it."""
    import av
    wav = Path(wav)
    final = m4a_path(wav)
    if final.exists():
        raise FileExistsError("%s is there already" % final.name)
    tmp = final.with_name(final.name + ".tmp")
    src = WavSource(wav)
    try:
        out = av.open(str(tmp), "w", format="mp4")
        try:
            st = out.add_stream("aac", rate=src.rate, layout="stereo")
            st.bit_rate = M4A_BITRATE
            for pos in range(0, src.frames, src.rate):
                x = src.read(pos, src.rate)
                frame = av.AudioFrame.from_ndarray(
                    np.ascontiguousarray((np.clip(x, -1, 1) * 32767).astype("<i2")).reshape(1, -1), format="s16", layout="stereo")
                frame.sample_rate = src.rate
                for packet in st.encode(frame):
                    out.mux(packet)
            for packet in st.encode(None):
                out.mux(packet)
        finally:
            out.close()
        seconds = src.frames / src.rate
    finally:
        src.close()
    check = AvSource(tmp)
    try:
        if abs(check.frames / check.rate - seconds) > 0.5 or (seconds >= 1 and not len(check.read(max(0, check.frames - check.rate), check.rate))):
            raise RuntimeError("The M4A did not come out whole")
    finally:
        check.close()
    os.replace(tmp, final)
    wav.unlink()
    return final


def cli(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2 or argv[0] != "shrink":
        print("python -m localrecorder.audio shrink <recording.wav>", file=sys.stderr)
        return 2
    from .transcribe import lower_priority
    lower_priority()   # a call or a recording comes first
    try:
        path = shrink(argv[1])
        print(json.dumps({"state": "Done", "path": str(path)}), flush=True)
        return 0
    except Exception as e:
        tmp = m4a_path(argv[1]).with_name(m4a_path(argv[1]).name + ".tmp")
        try:
            tmp.unlink()
        except OSError:
            pass
        print(json.dumps({"state": "Error", "detail": "%s: %s" % (e.__class__.__name__, e)}), flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(cli())
