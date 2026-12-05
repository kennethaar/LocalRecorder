"""Plays a recording from any second: both sides mixed, in both ears, so it sounds like the call
did. Each side is evened out first, so a loud microphone does not drown out the others; the file
itself is not changed. It is read a tenth of a second at a time, so a 4-hour recording starts at
once. WAV or M4A."""
import threading

from . import audio

BLOCK_SECONDS = 0.1
MEASURE_AFTER = 1.0   # s
_starting = threading.Lock()


def speakers(rate):
    """The default speakers, through the same library that records."""
    import soundcard
    return soundcard.default_speaker().player(samplerate=rate, channels=2, blocksize=int(rate * 0.02))


class Player:
    def __init__(self, path, output=None):
        self.path = str(path)
        self.rate, self.frames = audio.length(self.path)   # the header only: the window opens at once
        self.output = output or (lambda: speakers(self.rate))
        # (Others, Me): measured in the background, so it is ready before a line is clicked; a
        # moment after it opens, so the window is not slowed while it is built. The first play
        # starts it at once.
        self.gains = None
        self._measured = threading.Thread(target=self._measure, daemon=True)
        self._start_measure = threading.Timer(MEASURE_AFTER, self._measure_now)
        self._start_measure.daemon = True
        self._start_measure.start()
        self.duration = self.frames / self.rate
        self._pos = 0          # frames
        self._stop = threading.Event()
        self._thread = None
        self.error = ""

    def _measure_now(self):
        with _starting:
            if not self._measured.is_alive() and self._measured.ident is None:
                self._measured.start()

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
        self._measure_now()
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

    def let_go(self):
        """Stops and closes the file, so it can be renamed (Windows will not rename an open
        file). Playing again opens it at self.path."""
        self.pause()
        self._start_measure.cancel()
        with _starting:
            started = self._measured.ident is not None
        if started:
            self._measured.join()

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

    def _measure(self):
        try:
            src = audio.open_source(self.path)
            try:
                self.gains = audio.side_gains(src)
            finally:
                src.close()
        except Exception:
            self.gains = (1.0, 1.0)

    def _feed(self, out, stop):
        import numpy as np   # here: the window opens before numpy has loaded
        block = int(self.rate * BLOCK_SECONDS)
        self._measured.join()
        src = audio.open_source(self.path)
        try:
            g = np.array(self.gains, np.float32)
            while not stop.is_set() and self._pos < self.frames:
                x = src.read(self._pos, block)
                if not len(x):
                    break
                mix = np.clip(x @ g, -1, 1)
                out.play(np.stack([mix, mix], axis=1))
                self._pos += len(x)
        finally:
            src.close()
        if self._pos >= self.frames:
            self._pos = self.frames
