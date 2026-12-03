"""The transcriber: writes down a recording on this PC with faster-whisper. Nothing is uploaded.

    python -m localrecorder.transcribe <recording> <out.tsv> [--hint TEXT] [--model NAME]

The left channel is what the user heard (Others), the right channel their microphone (Me), so
no speaker detection is needed. Progress goes to stdout, one JSON object per line:

    {"state": "Working", "percent": 0-100, "step": 1-4, "detail": ..., "download": ...}
    {"state": "Done"} / {"state": "Error", "detail": ...}

Steps: 1 get and load the speech model, 2 find where people speak, 3 write down what others
said, 4 write down what you said. Each side is saved as a part when written down, so a new try
after a crash or Cancel goes on where the last one stopped. Details go to the app's log.

Why not WhisperX: the channels already say who spoke, so its speaker detection is never used,
and its word-timing step needs torch (several GB on Linux) plus a word-timing model per
language. faster-whisper's batched pipeline is the same speech model and the same speech
finder (Silero VAD) without them.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path

from . import log
from .transcript import remove_echo

SAMPLE_RATE = 16000
FAST_MODEL = "large-v3-turbo"   # English: as good, several times faster
FULL_MODEL = "large-v3"         # every other language: turbo makes more mistakes there
BATCH_SIZES = (8, 4, 1)   # pieces of 30 s the speech model works on at once


def emit(**kw):
    sys.stdout.write(json.dumps(kw) + "\n")
    sys.stdout.flush()


def say(text):
    log.write(text, "transcribe")


# ------------------------------------------------------------------ model download with progress
def size_text(done, total):
    if total >= 1e9:
        return "%.1f of %.1f GB" % (done / 1e9, total / 1e9)
    return "%d of %d MB" % (round(done / 1e6), round(total / 1e6))


def time_left_text(seconds):
    if seconds is None:
        return "working out the time left"
    if seconds < 60:
        return "less than a minute left"
    hours, minutes = divmod(round(seconds / 60), 60)
    if not hours:
        return "about %d min left" % minutes
    return "about %d h %d min left" % (hours, minutes) if minutes else "about %d h left" % hours


def folder_bytes(folder):
    total = 0
    for top, _, files in os.walk(folder):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(top, name))
            except OSError:
                pass
    return total


def get_speech_model(model_name, stall=300):
    """Downloads the speech model the first time, showing how far it is. Returns its folder."""
    from faster_whisper.utils import _MODELS, download_model
    from huggingface_hub import HfApi, constants, try_to_load_from_cache

    repo = _MODELS.get(model_name, model_name)
    cached = try_to_load_from_cache(repo, "model.bin")
    if isinstance(cached, str):
        say("Speech model %s is on this PC" % repo)
        return os.path.dirname(cached)
    patterns = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]
    try:
        info = HfApi().model_info(repo, files_metadata=True, timeout=30)
        total = sum(s.size or 0 for s in info.siblings if any(fnmatch.fnmatch(s.rfilename, p) for p in patterns))
    except Exception as e:
        raise RuntimeError("Could not reach the speech model download. Check the internet connection and try again. (%s)" % e)
    folder = os.path.join(constants.HF_HUB_CACHE, "models--" + repo.replace("/", "--"))
    result, error = [], []

    def run():
        try:
            result.append(download_model(model_name))
        except BaseException as e:
            error.append(e)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    begin = moved = time.time()
    first = done = folder_bytes(folder)
    say("Downloading %s: %s" % (repo, size_text(done, total)))
    while t.is_alive():
        t.join(0.5)
        now, size = time.time(), folder_bytes(folder)
        if size != done:
            done, moved = size, now
        if now - moved >= stall:
            raise RuntimeError("The speech model download stopped. Check the internet connection and try again.")
        rate = (done - first) / max(now - begin, 0.001)
        left = max(total - done, 0) / rate if rate > 0 else None
        emit(state="Working", percent=0, step=1, detail="Downloading the speech model",
             download="Downloading the speech model, only this first time: %s, %s." % (size_text(min(done, total), total), time_left_text(left)))
    if error:
        raise RuntimeError("Could not download the speech model. Check the internet connection and try again. (%s)" % error[0])
    say("Downloaded %s in %.0f s" % (repo, time.time() - begin))
    return result[0]


# ------------------------------------------------------------------ parts, for resuming
def part_paths(wav, work_dir, model_name):
    """Where each finished side is kept until the transcript is done. The name depends on the
    recording, its size and time, and the model, so a part never belongs to another file."""
    st = os.stat(wav)
    key = "%s|%d|%d|%s" % (os.path.abspath(wav).lower(), st.st_size, int(st.st_mtime), model_name)
    name = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
    folder = Path(work_dir) / "parts"
    return {speaker: folder / ("%s.%s.tsv" % (name, speaker)) for speaker in ("Others", "Me")}


def read_part(path):
    """(language, rows) of a saved part, or None."""
    try:
        lines = Path(path).read_text(encoding="utf-8").split("\n")
    except OSError:
        return None
    if not lines or not lines[0].startswith("# language="):
        return None
    return lines[0][len("# language="):], [l for l in lines[1:] if l and not l.startswith("#")]


def write_part(path, language, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("# language=%s\n" % language + "".join(r + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


# ------------------------------------------------------------------ audio
def lowpass(rate, cutoff, taps=127):
    """A windowed-sinc low-pass filter."""
    import numpy as np
    n = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * cutoff / rate * n) * np.kaiser(taps, 8.0)
    return (h / h.sum()).astype(np.float32)


def read_channels(wav):
    """(left, right) as float32 mono at 16 kHz. The recording (WAV or M4A) is read here, in
    blocks, rather than by faster-whisper's reader, which breaks whenever PyAV changes its API."""
    import numpy as np
    from .audio import open_source

    left, right = [], []
    src = open_source(wav)
    try:
        rate = src.rate
        whole = rate % SAMPLE_RATE == 0
        factor = rate // SAMPLE_RATE if whole else 0
        h = lowpass(rate, 0.45 * SAMPLE_RATE) if factor > 1 else None
        tail = np.zeros((0, 2), np.float32)
        pos = 0
        while True:
            data = src.read(pos, rate * 60)
            if not len(data):
                break
            pos += len(data)
            if factor == 1:
                out = data
            elif factor > 1:
                # Filter with the block before's tail, so block edges leave no clicks, then keep
                # every factor-th sample.
                buf = np.concatenate([tail, data])
                keep = len(buf) - (len(h) - 1)
                usable = keep - keep % factor
                out = np.stack([np.convolve(buf[:, c], h, "valid")[:usable:factor] for c in (0, 1)], 1)
                tail = buf[usable:]
            else:
                t = np.arange(0, len(data), rate / SAMPLE_RATE)
                out = np.stack([np.interp(t, np.arange(len(data)), data[:, c]) for c in (0, 1)], 1)
            left.append(out[:, 0].astype(np.float32))
            right.append(out[:, 1].astype(np.float32))
    finally:
        src.close()
    if not left:
        return np.zeros(0, np.float32), np.zeros(0, np.float32)
    return np.concatenate(left), np.concatenate(right)


def silent(channel):
    """True when a channel is silence, as with Only me: then it is not written down. Rounding can
    leave a stray 1/32768; anything louder than that counts as sound."""
    import numpy as np
    return len(channel) == 0 or float(np.max(np.abs(channel))) <= 1.5 / 32768


def language_sample(left, right):
    """The 30 seconds with the most sound, so silence at the start does not decide the language."""
    import numpy as np
    mix = (left + right) / 2
    seconds = len(mix) // SAMPLE_RATE
    if seconds <= 30:
        return mix
    energy = np.square(mix[: seconds * SAMPLE_RATE].reshape(seconds, SAMPLE_RATE)).mean(axis=1)
    start = int(np.convolve(energy, np.ones(30), "valid").argmax()) * SAMPLE_RATE
    return mix[start: start + 30 * SAMPLE_RATE]


def out_of_memory(e):
    text = str(e).lower()
    return isinstance(e, MemoryError) or any(w in text for w in (
        "out of memory", "not enough memory", "can't allocate memory", "failed to allocate", "bad_alloc"))


PAUSE = 1.0   # seconds between two words that start a new line


def rows_of(segments, speaker):
    """One row per stretch of speech. Whisper's segments can span 30 s and several turns of a
    call, so they are split where the words pause, using the words' own times."""
    rows = []

    def add(start, end, words):
        text = " ".join(" ".join(words).split())
        if text:
            rows.append("%.3f\t%.3f\t%s\t%s" % (start, end, speaker, text))

    for s in segments:
        words = getattr(s, "words", None)
        if not words:
            add(s.start, s.end, [str(s.text)])
            continue
        line, start, end = [], words[0].start, words[0].end
        for w in words:
            if line and w.start - end >= PAUSE:
                add(start, end, line)
                line, start = [], w.start
            line.append(w.word)
            end = w.end
        add(start, end, line)
    return rows


def model_for(language):
    """The speech model for the language heard. Picked here, not asked: the language is known
    after the first seconds anyway."""
    return FAST_MODEL if language == "en" else FULL_MODEL


def thread_count(recording, cpus=None):
    """Every core when no recording runs; half while one does, to leave the PC free for the
    call. The transcriber runs below normal priority either way."""
    cpus = cpus or os.cpu_count() or 2
    return max(1, cpus // 2) if recording else cpus


def lower_priority():
    """Below normal priority: a new recording may start while this runs."""
    try:
        if sys.platform == "win32":
            # The handle types must be declared: by default ctypes cuts the process handle
            # to 32 bits on 64-bit Windows, and the call quietly fails.
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32")
            k.GetCurrentProcess.restype = wintypes.HANDLE
            k.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)
        else:
            os.nice(10)
    except Exception:
        pass


# ------------------------------------------------------------------ main
def load_model(name, threads):
    from faster_whisper import WhisperModel
    path = get_speech_model(name)
    emit(state="Working", percent=0, step=1, detail="Loading the speech model")
    t = time.time()
    model = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=threads)
    say("Speech model %s loaded in %.1f s, %d threads" % (name, time.time() - t, threads))
    return model


def main(wav, out, hint="", model_name=None, work_dir=None, threads=None):
    """model_name: None picks it from the language heard."""
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    # The Xet backend writes the model only when it is complete, so its progress cannot be seen
    # and a slow but healthy download would look stuck. Plain HTTP writes as it goes.
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    lower_priority()
    work_dir = work_dir or Path(out).parent
    say("=== Transcribing %s ===" % os.path.basename(wav))
    parts = part_paths(wav, work_dir, model_name or "auto")
    saved = {sp: read_part(p) for sp, p in parts.items()}
    if any(saved.values()):
        say("Going on where it stopped: %s already written down" % ", ".join(k for k, v in saved.items() if v))
    emit(state="Working", percent=0, step=1, detail="Getting ready")
    language = next((p[0] for p in saved.values() if p), None)
    speakers = [("Others", "Writing down what others said"), ("Me", "Writing down what you said")]
    to_write = [s for s, _ in speakers if saved[s] is None]

    if to_write:
        t = time.time()
        left, right = read_channels(wav)
        say("%.0f s of audio, read in %.1f s" % (len(left) / SAMPLE_RATE, time.time() - t))
        audio = {"Others": left, "Me": right}
        for sp in list(to_write):
            if silent(audio[sp]):
                say("%s is silent: skipped" % sp)
                to_write.remove(sp)
                saved[sp] = (language or "", [])
    if to_write:
        from faster_whisper import BatchedInferencePipeline
        threads = threads or thread_count(recording=True)
        # The language is found with the fast model; a resumed transcript knows it already.
        loaded = model_name or (model_for(language) if language else FAST_MODEL)
        model = load_model(loaded, threads)
        if language is None:
            emit(state="Working", percent=0, step=2, detail="Finding the language")
            sample = language_sample(left, right)
            try:
                language = model.detect_language(sample)[0]
            except Exception:
                language = model.transcribe(sample, beam_size=1)[1].language
            say("Language: %s" % language)
        wanted = model_name or model_for(language)
        if wanted != loaded:
            del model
            model = load_model(wanted, threads)
        pipe = BatchedInferencePipeline(model)

        share = 100 / len(to_write)
        for i, sp in enumerate(to_write):
            base = i * share
            step = 3 if sp == "Others" else 4
            label = dict(speakers)[sp]
            emit(state="Working", percent=round(base), step=2 if i == 0 else step, detail="Finding where people speak" if i == 0 else label)
            segments = None
            for k, size in enumerate(BATCH_SIZES):
                try:
                    t = time.time()
                    # With timestamps, a 30 s piece comes back as sentences with their own
                    # times; without, as one line, and the turns of a call run together.
                    gen, info = pipe.transcribe(audio[sp], language=language, batch_size=size,
                                                initial_prompt=hint.strip() or None, without_timestamps=False,
                                                word_timestamps=True)
                    segments = []
                    for s in gen:
                        segments.append(s)
                        pct = base + share * min(1.0, s.end / max(info.duration, 1))
                        emit(state="Working", percent=round(pct), step=step, detail=label)
                    say("%s written down in %.0f s (%d lines, batch %d)" % (sp, time.time() - t, len(segments), size))
                    break
                except Exception as e:
                    if not out_of_memory(e) or k == len(BATCH_SIZES) - 1:
                        raise
                    say("Out of memory with %d pieces at once (%r); trying again with %d" % (size, e, BATCH_SIZES[k + 1]))
            write_part(parts[sp], language, rows_of(segments, sp))
            saved[sp] = read_part(parts[sp])

    rows = saved["Others"][1] + saved["Me"][1]
    cleaned = remove_echo(rows)
    say("Echo of others left out of Me: %d lines changed or removed" % len(set(rows) - set(cleaned)))
    tmp = Path(str(out) + ".tmp")
    tmp.write_text("".join(r + "\n" for r in cleaned), encoding="utf-8")
    tmp.replace(out)
    for p in parts.values():
        try:
            p.unlink()
        except OSError:
            pass
    say("Transcript ready: %d lines" % len(cleaned))
    emit(state="Done", percent=100, step=4, detail="Transcript ready")


def cli(argv=None):
    p = argparse.ArgumentParser(prog="localrecorder.transcribe")
    p.add_argument("wav")
    p.add_argument("out")
    p.add_argument("--hint", default="")
    p.add_argument("--model", default=None, help="a speech model; picked from the language when left out")
    p.add_argument("--threads", type=int, default=0)
    a = p.parse_args(argv)
    try:
        main(a.wav, a.out, a.hint, a.model, threads=a.threads or None)
        return 0
    except BaseException as e:
        import traceback
        say("Failed: " + traceback.format_exc())
        emit(state="Error", detail=str(e) or e.__class__.__name__)
        return 1


if __name__ == "__main__":
    sys.exit(cli())
