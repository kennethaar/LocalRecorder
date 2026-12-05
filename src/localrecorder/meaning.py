"""Search by meaning: "doctor" finds "four emails from the hospital", in any language.

A small multilingual model (paraphrase-multilingual-MiniLM-L12-v2, 135 MB, on this PC like the
speech model) turns text into vectors that point the same way when they mean the same. Each
transcript is indexed once, when it is written, beside the app's data: every line, and every line
with its neighbours (a line like "Yeah." means little alone). A search scores the stretches, keeps
those far above the rest (Z_MIN standard deviations over every transcript), and shows of each run
of neighbours the one line that matches best by itself.

It runs on onnxruntime and tokenizers, which faster-whisper already brings.
"""
import hashlib
import os
import re
import threading
from pathlib import Path

import numpy as np

from . import naming, transcript
from .paths import app_dir

REPO = "Xenova/paraphrase-multilingual-MiniLM-L12-v2"
FILES = ("onnx/model_quantized.onnx", "tokenizer.json")
Z_MIN = 3.5          # how far above the rest a stretch must score to be shown
MIN_WORDS = 4        # shorter lines ("Yes, sure.") are never shown as similar
MIN_POOL = 20        # fewer lines than this: too few to tell what stands out
MAX_LINES = 10


# ------------------------------------------------------------------ one worker in the background
_pool = None
_model = None
_stopping = threading.Event()
BATCH = 32           # lines embedded at a time; exit waits for one batch at most


class Stopped(Exception):
    """The app is exiting: the work in hand is dropped and done again at the next start."""


def stop():
    """At exit: the meaning thread stops after the batch in hand, and nothing waiting starts.
    Python waits for this thread before the process ends, so a long transcript being indexed
    would otherwise keep the app from closing for a minute or more."""
    _stopping.set()
    if _pool is not None:
        _pool.shutdown(wait=False, cancel_futures=True)


def submit(fn):
    """Runs fn on the one meaning thread, so the model is loaded once and indexes are never
    written twice at the same time. Returns a Future."""
    global _pool
    if _pool is None:
        from concurrent.futures import ThreadPoolExecutor
        _pool = ThreadPoolExecutor(1, thread_name_prefix="meaning")
    return _pool.submit(fn)


def shared_model():
    """The model, loaded once; only from the meaning thread."""
    global _model
    if _model is None:
        _model = Model()
    return _model


def index_folder(folder):
    """Indexes every transcript that has none. On the meaning thread."""
    todo = missing(folder)
    if todo:
        model = shared_model()
        for srt in todo:
            if _stopping.is_set():
                raise Stopped()
            build_index(model, srt)
    return len(todo)


def model_ready() -> bool:
    from huggingface_hub import try_to_load_from_cache
    return all(isinstance(try_to_load_from_cache(REPO, f), str) for f in FILES)


class Model:
    """Loads the model, downloading it the first time (needs the internet once)."""

    def __init__(self):
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer
        model, tok = (hf_hub_download(REPO, f) for f in FILES)
        self.tok = Tokenizer.from_file(tok)
        self.tok.enable_truncation(128)
        self.tok.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 4)   # in the background
        self.session = ort.InferenceSession(model, opts, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}

    def embed(self, texts):
        """Unit vectors, one per text."""
        out = []
        for k in range(0, len(texts), 32):
            enc = self.tok.encode_batch(list(texts[k:k + 32]))
            ids = np.array([e.ids for e in enc], np.int64)
            mask = np.array([e.attention_mask for e in enc], np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            hidden = self.session.run(None, feed)[0]
            v = (hidden * mask[..., None]).sum(1) / np.maximum(mask.sum(1, keepdims=True), 1)
            out.append(v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9))
        return np.concatenate(out) if out else np.zeros((0, 1), np.float32)


# ------------------------------------------------------------------ the index of each transcript
def index_path(srt) -> Path:
    key = hashlib.sha1(str(Path(srt)).lower().encode("utf-8")).hexdigest()[:20]
    return app_dir() / "meaning" / (key + ".npz")


def _stamp(srt) -> float:
    return Path(srt).stat().st_mtime


def load_index(srt):
    """(lines, stretches) as arrays, or None when there is none for this version of the file."""
    try:
        with np.load(index_path(srt)) as z:
            if float(z["mtime"]) != _stamp(srt):
                return None
            return z["lines"].astype(np.float32), z["stretches"].astype(np.float32)
    except (OSError, KeyError, ValueError):
        return None


def _embed(model, texts):
    """model.embed a batch at a time, so exit can stop it in between."""
    out = []
    for k in range(0, len(texts), BATCH):
        if _stopping.is_set():
            raise Stopped()
        out.append(model.embed(texts[k:k + BATCH]))
    return np.concatenate(out)


def build_index(model, srt):
    segs = transcript.parse_srt(Path(srt).read_text(encoding="utf-8"))
    texts = [s.text for s in segs]
    stretches = [" ".join(texts[max(0, i - 1): i + 2]) for i in range(len(texts))]
    lines, around = (_embed(model, texts), _embed(model, stretches)) if texts else (np.zeros((0, 1)), np.zeros((0, 1)))
    path = index_path(srt)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.npz")
    np.savez(tmp, mtime=np.float64(_stamp(srt)), lines=lines.astype(np.float16), stretches=around.astype(np.float16))
    tmp.replace(path)


def _transcripts(folder):
    try:
        wavs = sorted(naming.recordings(folder), key=lambda p: p.name, reverse=True)
    except OSError:
        return []
    return [(w, naming.transcript_path(w, "srt")) for w in wavs if naming.transcript_path(w, "srt").exists()]


def missing(folder) -> list[Path]:
    """Transcripts with no index yet, or an old one."""
    return [srt for _, srt in _transcripts(folder) if load_index(srt) is None]


def similar(model, folder, query, exact) -> list[transcript.MeetingHits]:
    """Lines that may be about the query, newest meeting first. exact: {recording: line indexes}
    already shown as exact matches, left out here."""
    if not query.strip():
        return []
    found = []
    for wav, srt in _transcripts(folder):
        index = load_index(srt)
        if index is None:
            continue
        segs = transcript._segments(srt)
        if len(segs) != len(index[0]):
            continue
        found.append((wav, segs, index))
    if sum(len(segs) for _, segs, _ in found) < MIN_POOL:
        return []
    q = model.embed(["%s" % query.strip()])[0].astype(np.float32)
    scores = [(index[1] @ q, index[0] @ q) for _, _, index in found]
    long_enough = [np.array([len(re.findall(r"\w+", s.text)) >= MIN_WORDS for s in segs], bool)
                   for _, segs, _ in found]

    def standing(values):
        pool = np.concatenate(values)
        return float(pool.mean()), float(pool.std()) or 1.0
    around_mean, around_spread = standing([s for s, _ in scores])
    # Lines alone are measured against lines that could be shown, not against "Yes." and "Right."
    alone_mean, alone_spread = standing([a[ok] for (_, a), ok in zip(scores, long_enough)] or [np.zeros(1)])
    picked = []
    for (wav, segs, _), (around, alone), ok in zip(found, scores, long_enough):
        skip = exact.get(wav, set())
        # A line stands out with its neighbours, or by itself when the talk around it is about
        # something else ("Claude is crazy expensive" among lines that were not about cost).
        z = np.maximum((around - around_mean) / around_spread,
                       np.where(ok, (alone - alone_mean) / alone_spread, -np.inf))
        # Neighbours match together, since each stretch holds its neighbours. Of each run, the
        # line that matches best by itself; a run around an exact match is that match.
        run = []
        for i in [int(k) for k in np.flatnonzero(z >= Z_MIN)] + [None]:
            if run and (i is None or i != run[-1] + 1):
                shown = [k for k in run if ok[k]]
                if shown and not skip & set(run):
                    best = max(shown, key=lambda k: alone[k])
                    picked.append((float(z[best]), wav, best, segs[best]))
                run = []
            if i is not None:
                run.append(i)
    picked = sorted(picked, key=lambda p: -p[0])[:MAX_LINES]
    out = []
    for wav, _, _ in found:
        lines = sorted((i, s) for _, w, i, s in picked if w == wav)
        if lines:
            out.append(transcript.MeetingHits(wav, lines))
    return out
