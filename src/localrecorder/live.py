"""Writes down a recording while it runs, so the transcript is ready soon after Stop.

    python -m localrecorder.live <recording.partial.wav> <work dir>

Every few seconds it reads what the capture has added to the WAV. Each side's finished stretches
of speech (ended at least MARGIN seconds before what is recorded so far) are written down on one
core per side: two threads, one shared speech model, below normal priority. After each stretch
the side's live part is saved: the language, the model, how far it got (a 16 kHz sample
position) and its lines, with times from the start of the recording. The transcriber picks the
parts up after Stop and writes down only the rest (transcribe.main).

The language is found once the sides hold enough speech, with the fast model, as the
transcriber does. Nothing is downloaded during a call: when a model is not on this PC yet, it
does nothing and the transcriber does it all, as before.

It never writes to the recording, and opens it only to read, a moment at a time, letting the
capture rename it (Windows refuses to rename a file another program holds open, unless that
program allows it). It ends on "stop" or EOF on stdin, or when the recording is gone. The app
kills it before the capture is told to stop; a part is always whole (written then renamed), so
killing it loses at most the stretch in hand. No messages on stdout: there is nothing to show
(mockup A, 2026-12-06); the log says what it did.
"""
import hashlib
import os
import sys

if __name__ == "__main__":
    # One core per side: numpy's maths libraries must not start a thread per core of their own.
    # Only in the helper: the app imports this module for the part names.
    for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(_v, "1")

import threading  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

from . import log, transcribe, wav, words  # noqa: E402

SR = transcribe.SAMPLE_RATE
THREADS_PER_SIDE = 1    # the maintainer's limit (2026-12-06): one core for Others, one for Me
POLL = 2.0              # seconds between reads of the growing file
MARGIN = 2.0            # speech ending closer than this to the end may still be going on
BACKLOG = 30 * 60       # seconds a side may fall behind; past it the transcriber does the rest
LANGUAGE_SPEECH = 30    # seconds of speech, both sides together, before the language is found
LANGUAGE_WAIT = 180     # or, with less speech, after this long


def say(text):
    log.write(text, "live")


# ------------------------------------------------------------------ live parts
def part_paths(recording, work_dir):
    """Where each side's live part is kept. Named after the recording's path only: it grows
    while it is written, so its size and time say nothing."""
    key = hashlib.sha1(os.path.abspath(str(recording)).lower().encode("utf-8")).hexdigest()[:16]
    folder = Path(work_dir) / "live"
    return {sp: folder / ("%s.%s.tsv" % (key, sp)) for sp in ("Others", "Me")}


def write_part(path, language, model, until, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("# language=%s\n# model=%s\n# until=%d\n" % (language, model, until)
                   + "".join(r + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


def read_part(path):
    """(language, model, until, rows), or None."""
    try:
        lines = Path(path).read_text(encoding="utf-8").split("\n")
        head = dict(l[2:].split("=", 1) for l in lines[:3])
        return head["language"], head["model"], int(head["until"]), [l for l in lines[3:] if l and not l.startswith("#")]
    except (OSError, ValueError, KeyError):
        return None


def usable(path, model, frames):
    """(until, rows, language) of a live part made with this model for a recording of this many
    16 kHz frames, else None."""
    got = read_part(path)
    if not got or got[1] != model or got[2] > frames:
        return None
    return got[2], got[3], got[0]


def adopt(old, new, work_dir):
    """The recording was saved or renamed: its live parts go with it. Parts left by a recording
    that was never transcribed (a crash) are dropped after two days."""
    for sp, p in part_paths(old, work_dir).items():
        if p.exists():
            try:
                p.replace(part_paths(new, work_dir)[sp])
            except OSError:
                pass
    folder = Path(work_dir) / "live"
    try:
        for p in folder.iterdir():
            if time.time() - p.stat().st_mtime > 2 * 86400:
                p.unlink()
    except OSError:
        pass


def remove(recording, work_dir):
    for p in part_paths(recording, work_dir).values():
        try:
            p.unlink()
        except OSError:
            pass


# ------------------------------------------------------------------ reading the growing file
def open_shared(path):
    """Opens for reading and lets others write, rename and delete the file meanwhile."""
    if sys.platform != "win32":
        return open(path, "rb")
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    GENERIC_READ, SHARE_ALL, OPEN_EXISTING = 0x80000000, 0x7, 3
    h = k.CreateFileW(str(path), GENERIC_READ, SHARE_ALL, None, OPEN_EXISTING, 0, None)
    if h in (None, wintypes.HANDLE(-1).value):
        raise FileNotFoundError(ctypes.get_last_error(), "Cannot open", str(path))
    return os.fdopen(msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY), "rb")


class Reader:
    """The recording's new sound since the last read, at 16 kHz. Reads only whole frames that
    are on disk; the header, rewritten each second, is not trusted for the length."""

    def __init__(self, path):
        self.path = path
        self.pos = 0
        self.down = transcribe.Downsampler(wav.RATE)

    def read(self):
        import numpy as np
        with open_shared(self.path) as f:
            size = os.fstat(f.fileno()).st_size - wav.HEADER
            n = (size - self.pos) // wav.BLOCK * wav.BLOCK
            if n <= 0:
                return np.zeros((0, 2), np.float32)
            f.seek(wav.HEADER + self.pos)
            data = f.read(n)
        n = len(data) // wav.BLOCK * wav.BLOCK
        self.pos += n
        x = np.frombuffer(data[:n], "<i2").reshape(-1, 2).astype(np.float32) / 32768
        return self.down.feed(x)


# ------------------------------------------------------------------ one side
class Side:
    """One side's sound not yet written down, from sample `until` on, and its lines so far."""

    def __init__(self, speaker, part, language=None, model=None):
        import numpy as np
        self.speaker, self.part = speaker, Path(part)
        self.language, self.model = language, model
        self.until, self.rows = 0, []
        self.buf = np.zeros(0, np.float32)
        self.full = False       # fell BACKLOG behind: takes no more; the transcriber does the rest
        self.lock = threading.Lock()

    def add(self, x):
        import numpy as np
        with self.lock:
            if self.full:
                return
            self.buf = np.concatenate([self.buf, x])
            if len(self.buf) > BACKLOG * SR:
                self.full = True
                say("%s is %d min behind: the rest is written down after Stop" % (self.speaker, BACKLOG // 60))

    def _move_to(self, until):
        with self.lock:
            cut = until - self.until
            if cut > 0:
                self.buf = self.buf[cut:].copy()
                self.until = until

    def step(self, find, recognize):
        """Writes down the finished stretches in what is here now. find(channel) -> [(start, end)]
        in samples; recognize(clip, start seconds) -> rows. True when it wrote something."""
        with self.lock:
            buf, start = self.buf, self.until
        edge = len(buf) - int(MARGIN * SR)
        if edge <= 0:
            return False
        spans = find(buf)
        done = []
        for a, b in spans:
            if b >= edge:
                break
            done.append((a, b))
        for a, b in done:
            self.rows += recognize(buf[a:b], (start + a) / SR)
            self._move_to(start + b)
            write_part(self.part, self.language, self.model, self.until, self.rows)
        if not spans or spans[0][0] >= edge:
            # Only silence before the edge: drop it, so a quiet side holds no sound.
            self._move_to(start + edge)
            write_part(self.part, self.language, self.model, self.until, self.rows)
        return bool(done)


# ------------------------------------------------------------------ the speech model
def recognizer(model, name, speaker, language):
    if name == transcribe.ENGLISH_MODEL:
        def rec(clip, start):
            r = model.recognize([clip])[0]
            return transcribe.piece_rows([(start, start + len(clip) / SR, r.tokens or [], r.timestamps or [])], speaker)
    else:
        told = words.prompt() or None   # Names and words: spelled the user's way
        def rec(clip, start):
            segs, _ = model.transcribe(clip, language=language, vad_filter=False, word_timestamps=True,
                                       condition_on_previous_text=False, initial_prompt=told)
            return transcribe.shift_rows(transcribe.rows_of(list(segs), speaker), start)
    return rec


def load(name, workers):
    """The speech model, already on this PC, with one thread per worker."""
    path = transcribe.cached_model(name)
    t = time.time()
    if name == transcribe.ENGLISH_MODEL:
        import onnx_asr
        import onnxruntime
        o = onnxruntime.SessionOptions()
        o.intra_op_num_threads = o.inter_op_num_threads = THREADS_PER_SIDE
        model = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v2", path, quantization="int8", sess_options=o).with_timestamps()
    else:
        from faster_whisper import WhisperModel
        model = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=THREADS_PER_SIDE, num_workers=workers)
    say("Speech model %s loaded in %.1f s, %d thread for each of %d sides" % (name, time.time() - t, THREADS_PER_SIDE, workers))
    return model


def find_language(sides):
    """The language, with the fast model on the two cores, from the loudest 30 s so far."""
    from faster_whisper import WhisperModel
    with sides[0].lock, sides[1].lock:
        n = min(len(sides[0].buf), len(sides[1].buf))
        left, right = sides[0].buf[:n].copy(), sides[1].buf[:n].copy()
    model = WhisperModel(transcribe.cached_model(transcribe.FAST_MODEL), device="cpu", compute_type="int8",
                         cpu_threads=2 * THREADS_PER_SIDE)
    sample = transcribe.language_sample(left, right)
    try:
        return model.detect_language(sample)[0]
    except Exception:
        return model.transcribe(sample, beam_size=1)[1].language


def speech_seconds(side, start):
    """Seconds of speech in the side's sound from sample start on (nothing is dropped from a
    side before the language is known, so positions stay put)."""
    with side.lock:
        buf = side.buf[start:].copy()
    return sum(b - a for a, b in transcribe.speech_stretches(buf)) / SR if len(buf) else 0


# ------------------------------------------------------------------ main
def main(recording, work_dir):
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    transcribe.lower_priority()
    say("=== Writing down while recording %s ===" % os.path.basename(recording))
    try:
        import faster_whisper  # noqa: F401  installed with the first transcript
        import numpy  # noqa: F401
    except ImportError:
        say("The transcriber is not installed yet: all is written down after Stop")
        return 0
    if not transcribe.cached_model(transcribe.FAST_MODEL):
        say("The speech models are not on this PC yet: all is written down after Stop")
        return 0
    stopping = threading.Event()

    def watch_stdin():
        for line in sys.stdin:
            if line.strip() == "stop":
                break
        stopping.set()
    threading.Thread(target=watch_stdin, daemon=True).start()

    parts = part_paths(recording, work_dir)
    sides = [Side(sp, parts[sp]) for sp in ("Others", "Me")]
    reader = Reader(recording)
    language, workers, last_check, heard, checked = None, [], 0.0, 0.0, 0
    while not stopping.is_set():
        try:
            x = reader.read()
        except OSError:
            say("The recording was saved or moved: done")
            break
        for i, side in enumerate(sides):
            side.add(x[:, i])
        seconds = reader.pos / wav.BLOCK / wav.RATE
        if language is None and seconds >= 60 and time.time() - last_check >= 15:
            last_check = time.time()
            heard += sum(speech_seconds(s, checked) for s in sides)   # only what is new
            checked = min(len(s.buf) for s in sides)
            if heard >= LANGUAGE_SPEECH or (seconds >= LANGUAGE_WAIT and heard >= 5):
                language = find_language(sides)
                name = transcribe.model_for(language)
                say("Language %s after %.0f s of speech: %s" % (language, heard, name))
                if not transcribe.cached_model(name):
                    say("Speech model %s is not on this PC yet: all is written down after Stop" % name)
                    return 0
                model = load(name, len(sides))
                for side in sides:
                    side.language, side.model = language, name
                    workers.append(threading.Thread(target=work, daemon=True, args=(
                        side, recognizer(model, name, side.speaker, language), stopping)))
                    workers[-1].start()
        stopping.wait(POLL)
    return 0


def work(side, rec, stopping):
    t, written = time.time(), 0
    while not stopping.is_set():
        try:
            if side.step(transcribe.speech_stretches, rec):
                written += 1
            else:
                if side.full:
                    break
                stopping.wait(POLL)
        except Exception as e:
            say("%s stopped: %r" % (side.speaker, e))
            return
    say("%s: %d lines, %.0f s written down, after %.0f s" % (side.speaker, len(side.rows), side.until / SR, time.time() - t))


def cli(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print("python -m localrecorder.live <recording.partial.wav> <work dir>")
        return 2
    try:
        return main(argv[0], argv[1])
    except BaseException:
        import traceback
        say("Failed: " + traceback.format_exc())
        return 1


if __name__ == "__main__":
    code = cli()
    sys.stdout.flush()
    os._exit(code)   # the worker threads may be in the middle of a stretch: do not wait for them
