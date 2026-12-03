"""The recording format: a 44-byte PCM header, 48 kHz, 16-bit, stereo; left = Others (what the
speakers played), right = Me (the microphone). The same as the Windows app, so either app can
transcribe the other's files.

The header is rewritten every second, so a crash leaves a file that needs at most its sizes
patched (recover())."""
import os
import struct
from pathlib import Path

RATE = 48000
CHANNELS = 2
WIDTH = 2
BLOCK = CHANNELS * WIDTH
HEADER = 44
# Classic WAV sizes are 32-bit. 5 hours is 3.5 GB, safely under 4 GB.
MAX_SECONDS = 5 * 3600


def header(data_bytes: int) -> bytes:
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + data_bytes, b"WAVE", b"fmt ", 16, 1, CHANNELS, RATE,
        RATE * BLOCK, BLOCK, WIDTH * 8, b"data", data_bytes,
    )


class Writer:
    """Appends stereo frames and keeps the header in step."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.f = open(self.path, "xb")   # never overwrite a file
        self.bytes = 0
        self.f.write(header(0))

    def write(self, pcm: bytes) -> None:
        self.f.write(pcm)
        self.bytes += len(pcm)

    @property
    def seconds(self) -> float:
        return self.bytes / (RATE * BLOCK)

    def checkpoint(self) -> None:
        pos = self.f.tell()
        self.f.seek(0)
        self.f.write(header(self.bytes))
        self.f.seek(pos)
        self.f.flush()
        try:
            os.fsync(self.f.fileno())
        except OSError:
            pass

    def close(self) -> None:
        if self.f.closed:
            return
        self.checkpoint()
        self.f.close()


def check(path: Path) -> tuple[int, int]:
    """(channels, data bytes) of a WAV this app wrote; raises ValueError for anything else."""
    with open(path, "rb") as f:
        h = f.read(HEADER)
    if len(h) < HEADER or h[:4] != b"RIFF" or h[8:16] != b"WAVEfmt " or h[36:40] != b"data":
        raise ValueError("not a Local Recorder WAV")
    channels, = struct.unpack("<H", h[22:24])
    data, = struct.unpack("<I", h[40:44])
    return channels, data


def recover(path: Path) -> bool:
    """Patches the sizes of a .partial.wav left by a crash to what is on disk, rounded down to a
    whole frame. False (and the file left alone) when it is not a file this app wrote."""
    path = Path(path)
    try:
        check(path)
        size = path.stat().st_size
    except (OSError, ValueError):
        return False
    data = (size - HEADER) // BLOCK * BLOCK
    data = min(data, 0xFFFFFFFF - 36)
    with open(path, "r+b") as f:
        f.write(header(data))
    return True
