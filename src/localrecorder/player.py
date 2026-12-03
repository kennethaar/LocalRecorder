"""Plays a recording from any second: both sides mixed, in both ears, so it sounds like the call
did. The file is read a tenth of a second at a time, so a 4-hour recording starts at once."""
import threading
import wave

import numpy as np

BLOCK_SECONDS = 0.1


def speakers(rate):
    """The default speakers, through the same library that records."""
    import soundcard
    return soundcard.default_speaker().player(samplerate=rate, channels=2, blocksize=int(rate * 0.02))


class Player:
    def __init__(self, path, output=None):
        self.path = str(path)
        with wave.open(self.path, "rb") as w:
            self.rate, self.channels, self.frames = w.getframerate(), w.getnchannels(), w.getnframes()
            if w.getsampwidth() != 2:
                raise ValueError("Not a 16-bit recording.")
        self.output = output or (lambda: speakers(self.rate))
        self.duration = self.frames / self.rate
        self._pos = 0          # frames
        self._stop = threading.Event()
        self._thread = None
        self.error = ""

    @property
    def position(self):
        return self._pos / self.rate

    @property
    def playing(self):
        return self._thread is not None and self._thread.is_alive()

    def play(self, seconds=None):
        """From seconds, or from where it paused."""
        self.pause()
        if seconds is not None:
            self._pos = int(max(0.0, min(seconds, self.duration)) * self.rate)
        if self._pos >= self.frames:
            self._pos = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
        self._thread.start()

    def seek(self, seconds):
        """Moves to seconds; keeps playing if it was."""
        if self.playing:
            self.play(seconds)
        else:
            self._pos = int(max(0.0, min(seconds, self.duration)) * self.rate)

    def pause(self):
        t = self._thread
        if t is not None:
            self._stop.set()
            t.join(2)
        self._thread = None

    def _run(self, stop):
        try:
            out = self.output()
            if hasattr(out, "__enter__"):
                with out as o:
                    self._feed(o, stop)
            else:
                self._feed(out, stop)
        except Exception as e:
            self.error = str(e)

    def _feed(self, out, stop):
        block = int(self.rate * BLOCK_SECONDS)
        with wave.open(self.path, "rb") as w:
            w.setpos(self._pos)
            while not stop.is_set() and self._pos < self.frames:
                raw = w.readframes(block)
                if not raw:
                    break
                x = np.frombuffer(raw, "<i2").reshape(-1, self.channels).astype(np.float32) / 32768
                mix = np.clip(x.sum(axis=1), -1, 1)
                out.play(np.stack([mix, mix], axis=1))
                self._pos += len(x)
        if self._pos >= self.frames:
            self._pos = self.frames
