"""The transcriber: writes down a recording on this PC with faster-whisper. Nothing is uploaded.

    python -m localrecorder.transcribe <recording> <out.tsv> [--hint TEXT] [--model NAME]
    python -m localrecorder.transcribe --stay    (jobs on stdin, models kept loaded: serve())

The left channel is what the user heard (Others), the right channel their microphone (Me), so
no speaker detection is needed for those two. Within Others, voices.py tells the people apart
at the end (tell_voices), after the echo is taken out of Me. Progress goes to stdout, one JSON object per line:

    {"state": "Working", "percent": 0-100, "step": 1-4, "detail": ..., "download": ...}
    {"state": "Done", "language": "sv"} / {"state": "Error", "detail": ...}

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
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from . import log, words
from .transcript import remove_echo

SAMPLE_RATE = 16000
FAST_MODEL = "large-v3-turbo"   # finds the language
FULL_MODEL = "large-v3"         # every language but English: turbo makes more mistakes there
ENGLISH_MODEL = "parakeet-tdt-0.6b-v2"   # English: NVIDIA Parakeet, many times faster than Whisper
PARAKEET_REPO = "istupakov/parakeet-tdt-0.6b-v2-onnx"
PARAKEET_FILES = ["config.json", "vocab.txt", "nemo128.onnx", "encoder-model.int8.onnx", "decoder_joint-model.int8.onnx"]
PARAKEET_STEP = 0.08            # Parakeet gives a time every 80 ms
BATCH_SIZES = (8, 4, 1)   # pieces of up to 30 s the speech model works on at once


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


def _model_files(model_name):
    """(repo, files to fetch, files that must be there)."""
    from . import voices
    if model_name == voices.MODEL:
        return voices.REPO, [voices.FILE], [voices.FILE]
    if model_name == ENGLISH_MODEL:
        return PARAKEET_REPO, PARAKEET_FILES, PARAKEET_FILES   # its files come down side by side
    from faster_whisper.utils import _MODELS
    return (_MODELS.get(model_name, model_name),
            ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"], ["model.bin"])


def cached_model(model_name):
    """The model's folder when it is on this PC, else None. Never downloads."""
    from huggingface_hub import try_to_load_from_cache
    repo, _, needed = _model_files(model_name)
    cached = [try_to_load_from_cache(repo, f, revision=_revision(model_name)) for f in needed]
    return os.path.dirname(cached[0]) if all(isinstance(c, str) for c in cached) else None


def _revision(model_name):
    """The one version of the model's files to fetch; None: the latest."""
    from . import voices
    return voices.REVISION if model_name == voices.MODEL else None


def get_speech_model(model_name, stall=300):
    """Downloads the speech model the first time, showing how far it is. Returns its folder."""
    from huggingface_hub import HfApi, constants, snapshot_download

    repo, patterns, _ = _model_files(model_name)
    revision = _revision(model_name)
    if model_name == ENGLISH_MODEL or revision:
        def download_model(_):
            return snapshot_download(repo, allow_patterns=patterns, revision=revision)
    else:
        from faster_whisper.utils import download_model
    folder = cached_model(model_name)
    if folder:
        say("Speech model %s is on this PC" % repo)
        return folder
    try:
        info = HfApi().model_info(repo, revision=revision, files_metadata=True, timeout=30)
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
    import hashlib   # here: the app imports this module for thread_count, and OpenSSL loads slowly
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


class Downsampler:
    """Stereo float32 at the recording's rate to 16 kHz, fed in pieces of any size. The output
    is the same however the input is cut, so a sample position counted while a recording grows
    (live.py) means the same sample to read_channels once it is saved."""

    def __init__(self, rate):
        import numpy as np
        self.rate = rate
        self.factor = rate // SAMPLE_RATE if rate % SAMPLE_RATE == 0 else 0
        self.h = lowpass(rate, 0.45 * SAMPLE_RATE) if self.factor > 1 else None
        self.tail = np.zeros((0, 2), np.float32)

    def feed(self, data):
        """(n, 2) at the recording's rate -> (m, 2) float32 at 16 kHz."""
        import numpy as np
        if self.factor == 1:
            return data.astype(np.float32)
        if self.factor > 1:
            # Filter with the piece before's tail, so piece edges leave no clicks, then keep
            # every factor-th sample.
            buf = np.concatenate([self.tail, data])
            keep = len(buf) - (len(self.h) - 1)
            if keep <= 0:
                self.tail = buf
                return np.zeros((0, 2), np.float32)
            usable = keep - keep % self.factor
            out = np.stack([np.convolve(buf[:, c], self.h, "valid")[:usable:self.factor] for c in (0, 1)], 1)
            self.tail = buf[usable:]
            return out.astype(np.float32)
        t = np.arange(0, len(data), self.rate / SAMPLE_RATE)
        return np.stack([np.interp(t, np.arange(len(data)), data[:, c]) for c in (0, 1)], 1).astype(np.float32)


def read_channels(wav):
    """(left, right) as float32 mono at 16 kHz. The recording (WAV or M4A) is read here, in
    blocks, rather than by faster-whisper's reader, which breaks whenever PyAV changes its API."""
    import numpy as np
    from .audio import open_source

    left, right = [], []
    src = open_source(wav)
    try:
        down = Downsampler(src.rate)
        pos = 0
        while True:
            data = src.read(pos, src.rate * 60)
            if not len(data):
                break
            pos += len(data)
            out = down.feed(data)
            left.append(out[:, 0])
            right.append(out[:, 1])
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


# Subtitle credits Whisper learned from films and writes over silence or noise ("Teksting av
# Nicolai Winther", "Subtitles by the Amara.org community"). Only a whole line that is a credit:
# the lead word, maybe "av"/"by"/":", then one to four capitalised names, nothing else.
_CREDIT = re.compile(
    r"(?i:teksting|tekstet|tekst|undertekst\w*|undertext\w*|oversatt|oversettelse|subtitles|subtitled"
    r"|captions?)(?:\s+(?i:av|by|ved|fra))?\s*:?\s+(?:[A-ZÆØÅÄÖ][\w.\-]*\s*){1,4}")


def is_credit(text):
    """True when a line is only a subtitle credit, never said in a call."""
    t = text.strip().rstrip(".!")
    if "amara.org" in t.lower() and len(t.split()) <= 8:
        return True
    return bool(_CREDIT.fullmatch(t))


def made_up(segment):
    """A segment Whisper wrote without hearing speech: a subtitle credit, or Whisper's own rule
    (no_speech_prob over 0.6 with avg_logprob under -1), which the batched pipeline used after
    Stop does not apply itself."""
    if is_credit(str(segment.text)):
        return True
    no_speech = getattr(segment, "no_speech_prob", None)
    logprob = getattr(segment, "avg_logprob", None)
    return no_speech is not None and logprob is not None and no_speech > 0.6 and logprob < -1.0


def rows_of(segments, speaker):
    """One row per stretch of speech. Whisper's segments can span 30 s and several turns of a
    call, so they are split where the words pause, using the words' own times. Lines Whisper
    made up over silence are left out (made_up)."""
    segments = [s for s in segments if not made_up(s)]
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


def shift_rows(rows, seconds):
    """Rows with their times moved later by seconds."""
    if not seconds:
        return list(rows)
    out = []
    for r in rows:
        start, end, rest = r.split("\t", 2)
        out.append("%.3f\t%.3f\t%s" % (float(start) + seconds, float(end) + seconds, rest))
    return out


class _Word:
    __slots__ = ("start", "end", "word")

    def __init__(self, start, end, word):
        self.start, self.end, self.word = start, end, word


class _Stretch:
    __slots__ = ("start", "end", "text", "words")

    def __init__(self, start, end, words):
        self.start, self.end, self.words = start, end, words
        self.text = "".join(w.word for w in words)


def piece_rows(stretches, speaker):
    """Rows from Parakeet: each stretch of speech is (start, end, pieces, piece times), the times
    counted from the stretch's start. A piece starting with a space starts a word; the rest
    (", " "lo") belong to the word before. A word ends 80 ms after its last piece, the stretch's
    last word where the stretch ends. Then lines split where the words pause, as with Whisper."""
    segments = []
    for start, end, pieces, times in stretches:
        words = []
        for piece, t in zip(pieces, times):
            at = start + t
            if piece.startswith(" ") or not words:
                words.append(_Word(at, at + PARAKEET_STEP, piece))
            else:
                words[-1].word += piece
                words[-1].end = at + PARAKEET_STEP
        if words:
            words[-1].end = max(words[-1].end, end)
            segments.append(_Stretch(start, end, words))
    return rows_of(segments, speaker)


def speech_stretches(channel):
    """Where someone speaks, as (start, end) sample positions, each at most 30 s: the same
    speech finder (Silero VAD) the Whisper pipeline uses."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    spans = get_speech_timestamps(channel, VadOptions(max_speech_duration_s=30, min_silence_duration_ms=500))
    return [(s["start"], s["end"]) for s in spans]


def parakeet_side(model, channel, speaker, batch, progress):
    """One side written down by Parakeet, as rows. progress(fraction) after each batch."""
    spans = speech_stretches(channel)
    stretches = []
    for i in range(0, len(spans), batch):
        group = spans[i:i + batch]
        for (a, b), r in zip(group, model.recognize([channel[a:b] for a, b in group])):
            stretches.append((a / SAMPLE_RATE, b / SAMPLE_RATE, r.tokens or [], r.timestamps or []))
        progress(min(1.0, (i + len(group)) / max(len(spans), 1)))
    return piece_rows(stretches, speaker)


def voice_model(threads):
    """The voiceprint model (voices.py), fetched the first time and checked."""
    from . import voices
    path = os.path.join(get_speech_model(voices.MODEL), voices.FILE)
    if not voices.check_model(path):
        raise RuntimeError("The voice model on this PC is not the one this app was made for")
    return voices.Embedder(path, threads)


def tell_voices(rows, channel, threads, embedder=None):
    """(rows, prints): the Others lines said by a name or Voice 1, 2... (voices.label). Telling
    voices apart is extra: when it cannot be done (no internet the first time, a broken model)
    the transcript comes as before, with Others, and the log says why."""
    from . import voices
    if not any(r.split("\t")[2:3] == ["Others"] for r in rows):
        return list(rows), {}
    try:
        t = time.time()
        known = voices.load()
        out, prints = voices.label(rows, channel, (embedder or voice_model)(threads).print_of, known)
        say("Voices: %d on the other side, %d of them named, in %.0f s" % (
            len(prints), sum(1 for k in prints if not voices.is_unknown(k)), time.time() - t))
        return out, prints
    except Exception as e:
        say("Voices not told apart: %r" % e)
        return list(rows), {}


def sizes_after_crash(trying, speaker):
    """How many pieces at once to try for a side. The speech engine can crash outright (a stack
    overflow in CTranslate2 with 8 pieces on 14 threads, 2026-12-07), which Python cannot catch:
    the size being tried is kept in the file trying until the side is done, so a file still there
    means the last run died with that size, and this one starts with a smaller one."""
    try:
        died = int(trying.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return BATCH_SIZES
    sizes = tuple(s for s in BATCH_SIZES if s < died) or BATCH_SIZES[-1:]
    say("The last try stopped while writing down %s with %d pieces at once; now %d" % (speaker, died, sizes[0]))
    return sizes


def model_for(language):
    """The speech model for the language heard. Picked here, not asked: the language is known
    after the first seconds anyway."""
    return ENGLISH_MODEL if language == "en" else FULL_MODEL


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
    path = get_speech_model(name)
    emit(state="Working", percent=0, step=1, detail="Loading the speech model")
    t = time.time()
    if name == ENGLISH_MODEL:
        import onnx_asr
        import onnxruntime
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        model = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v2", path, quantization="int8",
                                    sess_options=options).with_timestamps()
    else:
        from faster_whisper import WhisperModel
        model = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=threads)
    say("Speech model %s loaded in %.1f s, %d threads" % (name, time.time() - t, threads))
    return model


def _model(kept, name, threads, used):
    """kept: None loads it for this job alone; a dict (--stay) keeps what was loaded."""
    used.add((name, threads))
    if kept is None:
        return load_model(name, threads)
    if (name, threads) not in kept:
        kept[(name, threads)] = load_model(name, threads)
    else:
        say("Speech model %s still loaded" % name)
    return kept[(name, threads)]


def main(wav, out, hint="", model_name=None, work_dir=None, threads=None, kept=None):
    """model_name: None picks it from the language heard. kept: see _model; after the job it
    holds only the models this job used (at most two: the one that found the language, the one
    that wrote it down)."""
    used = set()
    try:
        _main(wav, out, hint, model_name, work_dir, threads, kept, used)
    finally:
        if kept is not None:
            for key in [k for k in kept if k not in used]:
                del kept[key]


def _main(wav, out, hint, model_name, work_dir, threads, kept, used):
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    # The Xet backend writes the model only when it is complete, so its progress cannot be seen
    # and a slow but healthy download would look stuck. Plain HTTP writes as it goes.
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    if kept is None:
        lower_priority()   # --stay: once, in serve()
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
    skipped, before = {"Others": 0.0, "Me": 0.0}, {"Others": [], "Me": []}   # the live part's share

    left = None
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
        # What was written down while it recorded (live.py): only the rest is left to do.
        from . import live
        live_parts = live.part_paths(wav, work_dir)
        if language is None and model_name != ENGLISH_MODEL:
            language = next((p[0] for p in map(live.read_part, live_parts.values()) if p), None)
        for sp in list(to_write):
            got = language and live.usable(live_parts[sp], model_name or model_for(language), len(audio[sp]))
            if not got:
                continue
            until, rows, _ = got
            say("%s: %d lines and %.0f s already written down while recording" % (sp, len(rows), until / SAMPLE_RATE))
            audio[sp], skipped[sp], before[sp] = audio[sp][until:], until / SAMPLE_RATE, rows
            if silent(audio[sp]):
                to_write.remove(sp)
                write_part(parts[sp], language, rows)
                saved[sp] = read_part(parts[sp])
    if to_write:
        from faster_whisper import BatchedInferencePipeline
        threads = threads or thread_count(recording=True)
        if model_name == ENGLISH_MODEL:
            language = "en"      # Parakeet knows only English, and cannot tell the language
        # The language is found with the fast model; a resumed transcript knows it already.
        loaded = model_name or (model_for(language) if language else FAST_MODEL)
        if language is None and not model_name and kept:
            # A Whisper model still loaded finds the language as well as the fast one.
            loaded = next((n for n, t in kept if t == threads and n != ENGLISH_MODEL), loaded)
        model = _model(kept, loaded, threads, used)
        if language is None:
            emit(state="Working", percent=0, step=2, detail="Finding the language")
            sample = language_sample(left, right)
            try:
                language = model.detect_language(sample)[0]
            except Exception:
                language = model.transcribe(sample, beam_size=1)[1].language
            say("Language: %s" % language)
        wanted = model_name or model_for(language)
        told = words.prompt(hint)   # Names and words, then the title
        if wanted != loaded:
            del model
            model = _model(kept, wanted, threads, used)
        parakeet = wanted == ENGLISH_MODEL
        pipe = None if parakeet else BatchedInferencePipeline(model)

        share = 100 / len(to_write)
        for i, sp in enumerate(to_write):
            base = i * share
            step = 3 if sp == "Others" else 4
            label = dict(speakers)[sp]
            emit(state="Working", percent=round(base), step=2 if i == 0 else step, detail="Finding where people speak" if i == 0 else label)

            def progress(fraction, base=base, step=step, label=label):
                emit(state="Working", percent=round(base + share * fraction), step=step, detail=label)

            rows = None
            trying = parts[sp].with_suffix(".try")
            sizes = sizes_after_crash(trying, sp)
            trying.parent.mkdir(parents=True, exist_ok=True)
            for k, size in enumerate(sizes):
                trying.write_text(str(size), encoding="utf-8")
                try:
                    t = time.time()
                    if parakeet:
                        # Parakeet takes no hint: names are written as heard.
                        rows = parakeet_side(model, audio[sp], sp, size, progress)
                    else:
                        # With timestamps, a 30 s piece comes back as sentences with their own
                        # times; without, as one line, and the turns of a call run together.
                        gen, info = pipe.transcribe(audio[sp], language=language, batch_size=size,
                                                    initial_prompt=told or None, without_timestamps=False,
                                                    word_timestamps=True)
                        segments = []
                        for s in gen:
                            segments.append(s)
                            progress(min(1.0, s.end / max(info.duration, 1)))
                        rows = rows_of(segments, sp)
                    say("%s written down in %.0f s (%d lines, batch %d)" % (sp, time.time() - t, len(rows), size))
                    break
                except Exception as e:
                    if not out_of_memory(e) or k == len(sizes) - 1:
                        trying.unlink(missing_ok=True)   # an error it could tell: no crash to step around
                        raise
                    say("Out of memory with %d pieces at once (%r); trying again with %d" % (size, e, sizes[k + 1]))
            trying.unlink(missing_ok=True)
            rows = before[sp] + shift_rows(rows, skipped[sp])
            write_part(parts[sp], language, rows)
            saved[sp] = read_part(parts[sp])

    rows = saved["Others"][1] + saved["Me"][1]
    cleaned = remove_echo(rows)
    say("Echo of others left out of Me: %d lines changed or removed" % len(set(rows) - set(cleaned)))
    # Who on the other side said what: after the echo is out, which needs Others as one side.
    emit(state="Working", percent=99, step=4, detail="Telling voices apart")
    others = None
    if any(r.split("\t")[2:3] == ["Others"] for r in cleaned):
        others = left if left is not None else read_channels(wav)[0]
    from . import voices
    cleaned, prints = tell_voices(cleaned, others, threads or thread_count(recording=True))
    voices.save_prints(str(out) + ".voices", prints)
    tmp = Path(str(out) + ".tmp")
    tmp.write_text("".join(r + "\n" for r in cleaned), encoding="utf-8")
    tmp.replace(out)
    for p in parts.values():
        try:
            p.unlink()
        except OSError:
            pass
    from . import live
    live.remove(wav, work_dir)
    say("Transcript ready: %d lines" % len(cleaned))
    emit(state="Done", percent=100, step=4, detail="Transcript ready", language=language or "")


def _parser():
    p = argparse.ArgumentParser(prog="localrecorder.transcribe")
    p.add_argument("wav")
    p.add_argument("out")
    p.add_argument("--hint", default="")
    p.add_argument("--model", default=None, help="a speech model; picked from the language when left out")
    p.add_argument("--threads", type=int, default=0)
    return p


def _job(argv, kept=None):
    a = _parser().parse_args(argv)
    try:
        main(a.wav, a.out, a.hint, a.model, threads=a.threads or None, kept=kept)
        return 0
    except BaseException as e:
        import traceback
        say("Failed: " + traceback.format_exc())
        emit(state="Error", detail=str(e) or e.__class__.__name__)
        return 1


def serve():
    """--stay (Settings: Keep the AI loaded): one job per line on stdin, its arguments as a JSON
    list, each ending in Done or Error as usual. The speech models stay loaded between jobs.
    stdin closing (the app exits, or the setting is turned off) ends it."""
    lower_priority()
    kept = {}
    for line in sys.stdin:
        if line.strip():
            _job(json.loads(line), kept)
    return 0


def cli(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--stay"]:
        return serve()
    return _job(argv)


if __name__ == "__main__":
    log.utf8_stdio()
    sys.exit(cli())
