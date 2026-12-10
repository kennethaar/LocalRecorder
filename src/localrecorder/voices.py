"""Voices: tells the people on the Others side apart, and names the ones the user named before.

The channels already say Me from Others (DESIGN.md section 1). Within Others, each line gets a
voiceprint: 256 numbers from Wespeaker's ResNet34 (CC BY 4.0, an ONNX file of 26 MB, run by the
onnxruntime the app already has, so still no torch). Lines whose prints are alike are one voice.
A voice like one in the user's list (voices.json in the app's folder) takes that name; the others
are "Voice 1", "Voice 2"... in the order they first speak, and the transcript window shows those
as "? 1", "? 2": click to name.

Each transcript keeps one print per voice beside the recording (<name>.voices, JSON), so naming
a voice later adds its print to the list without the audio. Prints are numbers, not sound: a
voice cannot be played back from one. Forget in Settings takes a name off the list.
"""
import json
import re
from pathlib import Path

from . import paths
from .naming import transcript_path

MODEL = "wespeaker-resnet34"                     # transcribe.get_speech_model fetches it
REPO = "Wespeaker/wespeaker-voxceleb-resnet34-LM"
FILE = "voxceleb_resnet34_LM.onnx"
REVISION = "f0c48c298fd835726c27956a5d617bad7115627e"
SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"

RATE = 16000
SAME = 0.35        # average likeness at which two groups of lines are one voice (same person: 0.57 and up,
                   # two people: 0.22 and below, on 4 s clips of four LibriVox readers)
KNOWN = 0.55       # likeness to a named print at which a voice takes that name
MIN_SECONDS = 1.0  # shorter lines are too short to tell a voice by; they join the closest one
FEW = 3.0          # seconds: a voice heard less than this joins the closest one
LONGEST = 20.0     # seconds of a line used for its print
KEEP = 10          # prints kept per name, the newest
UNKNOWN = "Voice %d"


# ------------------------------------------------------------------ the voiceprint
def fbank(samples):
    """80 log mel energies per 10 ms, as Kaldi computes them (25 ms Povey window, pre-emphasis
    0.97, no dither), from float samples in -1..1 at 16 kHz. The model was trained on these."""
    import numpy as np
    x = np.asarray(samples, np.float64) * 32768
    n, shift, fft = 400, 160, 512
    if len(x) < n:
        return np.zeros((0, 80), np.float32)
    count = 1 + (len(x) - n) // shift
    frames = np.lib.stride_tricks.as_strided(x, (count, n), (x.strides[0] * shift, x.strides[0])).copy()
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1]
    frames[:, 0] -= 0.97 * frames[:, 0]
    frames *= (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / (n - 1))) ** 0.85
    power = np.abs(np.fft.rfft(frames, fft)) ** 2
    return np.log(np.maximum(power[:, :fft // 2] @ _mel_banks(fft), np.finfo(np.float32).eps)).astype(np.float32)


_banks = {}


def _mel_banks(fft):
    import numpy as np
    if fft not in _banks:
        mel = lambda f: 1127.0 * np.log(1.0 + f / 700.0)
        low, high = mel(20.0), mel(RATE / 2)
        edges = low + np.arange(82) * (high - low) / 81
        bins = mel(np.arange(fft // 2) * RATE / fft)
        banks = np.zeros((fft // 2, 80))
        for m in range(80):
            left, centre, right = edges[m], edges[m + 1], edges[m + 2]
            up, down = (bins - left) / (centre - left), (right - bins) / (right - centre)
            banks[:, m] = np.where((bins > left) & (bins < right), np.minimum(up, down), 0.0)
        _banks[fft] = banks
    return _banks[fft]


class Embedder:
    """The voiceprint model, loaded once. print_of(samples) -> 256 numbers of length 1."""

    def __init__(self, path, threads=1):
        import onnxruntime
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])

    def print_of(self, samples):
        import numpy as np
        feats = fbank(samples)
        if not len(feats):
            return None
        feats -= feats.mean(axis=0)
        out = self.session.run(None, {"feats": feats[None]})[0][0]
        return unit(out)


def check_model(path):
    """True when the file is the one this app was made for (SHA-256)."""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest() == SHA256


def unit(v):
    import numpy as np
    v = np.asarray(v, np.float32)
    n = float(np.linalg.norm(v))
    return v / n if n else v


# ------------------------------------------------------------------ voices from prints
def cluster(prints, same=SAME):
    """Groups prints by voice: the two most alike groups (average likeness) join until none are
    alike enough. Returns a group number per print, numbered in the order they first appear."""
    import numpy as np
    if not len(prints):
        return []
    p = np.stack([unit(v) for v in prints])
    like = p @ p.T
    groups = [[i] for i in range(len(p))]
    total = like.copy()        # summed likeness between groups
    alive = list(range(len(p)))
    while len(alive) > 1:
        best, pair = same, None
        for a_i, a in enumerate(alive):
            for b in alive[a_i + 1:]:
                score = total[a, b] / (len(groups[a]) * len(groups[b]))
                if score >= best:
                    best, pair = score, (a, b)
        if pair is None:
            break
        a, b = pair
        groups[a] += groups[b]
        groups[b] = []
        total[a, :] += total[b, :]
        total[:, a] += total[:, b]
        alive.remove(b)
    label = [0] * len(p)
    order = sorted((min(groups[g]), g) for g in alive)
    for n, (_, g) in enumerate(order):
        for i in groups[g]:
            label[i] = n
    return label


def best_name(centre, known, at_least=KNOWN):
    """The name in known ({name: [prints]}) most like centre, or None if none is like enough."""
    import numpy as np
    best, name = at_least, None
    for who, prints in known.items():
        if not prints:
            continue
        score = float(np.max(np.stack([unit(v) for v in prints]) @ unit(centre)))
        if score >= best:
            best, name = score, who
    return name


def label(rows, channel, print_of, known):
    """The transcriber's rows (start, end, speaker, text with tabs) with each Others line's speaker
    replaced by its voice: a name from known, or Voice 1, Voice 2... Returns (rows, prints): one
    print per voice, to keep beside the recording. Me lines are left as they are. print_of(samples)
    gives a print, or None. With no Others line long enough to tell, the rows are unchanged."""
    import numpy as np
    lines = []
    for n, r in enumerate(rows):
        f = r.split("\t", 3)
        if len(f) == 4 and f[2] == "Others":
            start, end = float(f[0]), float(f[1])
            clip = channel[int(start * RATE):int(min(end, start + LONGEST) * RATE)]
            lines.append((n, end - start, print_of(clip) if len(clip) >= RATE * 0.4 else None))
    long_ = [(n, v) for n, length, v in lines if v is not None and length >= MIN_SECONDS]
    if not long_:
        return list(rows), {}
    length = {n: l for n, l, _ in lines}
    groups = cluster([v for _, v in long_])
    # A voice heard for under FEW seconds is more likely a line that came out odd than a
    # person: it joins the closest voice heard longer, when there is one.
    heard = [sum(length[n] for (n, _), g in zip(long_, groups) if g == k) for k in range(max(groups) + 1)]
    if max(heard) >= FEW:
        centre = lambda k: unit(np.mean([v for (_, v), g in zip(long_, groups) if g == k], axis=0))
        big = [k for k, s in enumerate(heard) if s >= FEW]
        big_centres = np.stack([centre(k) for k in big])
        moved = {k: big[int(np.argmax(big_centres @ centre(k)))] for k, s in enumerate(heard) if s < FEW}
        groups = [moved.get(g, g) for g in groups]
    first = {}
    for g in groups:                  # numbered again in the order they first speak
        first.setdefault(g, len(first))
    groups = [first[g] for g in groups]
    count = len(first)
    centres = [unit(np.mean([v for (_, v), g in zip(long_, groups) if g == k], axis=0)) for k in range(count)]
    of_row = {n: g for (n, _), g in zip(long_, groups)}
    last = 0
    for n, _, v in lines:   # short lines: the closest voice; too short to print: the voice before
        if n not in of_row:
            of_row[n] = int(np.argmax(np.stack(centres) @ v)) if v is not None else last
        last = of_row[n]
    names, unknown = [], 0
    for k in range(count):
        who = best_name(centres[k], known)
        if who is None:
            unknown += 1
            who = UNKNOWN % unknown
        names.append(who)
    out = list(rows)
    for n, g in of_row.items():
        start, end, _, text = out[n].split("\t", 3)
        out[n] = "\t".join((start, end, names[g], text))
    prints = {}
    for k, who in enumerate(names):
        prints.setdefault(who, []).append(centres[k])
    return out, {who: unit(np.mean(vs, axis=0)) for who, vs in prints.items()}


def is_unknown(speaker):
    return bool(re.fullmatch(UNKNOWN.replace("%d", r"\d+"), speaker or ""))


def clean_name(name):
    """A name as typed, made safe for the transcript files: one line, no colon or tab (the .srt
    has "speaker: text"), at most 40 letters. "" when nothing is left, or when it is Me or Others,
    which mean the two sides."""
    name = " ".join(re.sub(r"[:\t\r\n]", " ", name or "").split())[:40].strip()
    return "" if name.casefold() in ("me", "others") or is_unknown(name) else name


# ------------------------------------------------------------------ the user's list of names
def library_path() -> Path:
    return paths.app_dir() / "voices.json"


def load() -> dict:
    """{name: [prints]}, the voices the user named. {} when there is none or it cannot be read."""
    try:
        d = json.loads(library_path().read_text(encoding="utf-8"))
        return {str(k): [list(map(float, v)) for v in vs] for k, vs in d.get("voices", {}).items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def _save(lib):
    p = library_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"voices": {k: [[round(float(x), 5) for x in v] for v in vs] for k, vs in lib.items()}}),
                   encoding="utf-8")
    tmp.replace(p)


def names() -> list[str]:
    return sorted(load(), key=str.casefold)


def remember(name, print_) -> None:
    lib = load()
    lib.setdefault(name, []).append([float(x) for x in print_])
    lib[name] = lib[name][-KEEP:]
    _save(lib)


def forget(name) -> None:
    lib = load()
    if lib.pop(name, None) is not None:
        _save(lib)


# ------------------------------------------------------------------ prints beside a recording
def prints_path(recording) -> Path:
    return transcript_path(recording, "voices")


def write_prints(recording, prints) -> None:
    save_prints(prints_path(recording), prints)


def save_prints(path, prints) -> None:
    """{voice: print} as JSON at path; no file when there are none."""
    p = Path(path)
    if not prints:
        p.unlink(missing_ok=True)
        return
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps({k: [round(float(x), 5) for x in v] for k, v in prints.items()}), encoding="utf-8")
    tmp.replace(p)


def read_prints(recording) -> dict:
    try:
        d = json.loads(prints_path(recording).read_text(encoding="utf-8"))
        return {str(k): list(map(float, v)) for k, v in d.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def name_voice(recording, old, new) -> list:
    """The user named voice old in this recording new: the transcript files say new from now on,
    its print joins the list under new, and its to-dos are said by new. Returns the transcript's
    lines as they are now (transcript.parse_srt). new must come from clean_name."""
    from . import notes, transcript
    srt = transcript_path(recording, "srt")
    segs = transcript.parse_srt(srt.read_text(encoding="utf-8"))
    for s in segs:
        if s.speaker == old:
            s.speaker = new
    for ext, body in (("txt", transcript.text(segs)), ("srt", transcript.subtitles(segs))):
        p = transcript_path(recording, ext)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(body, encoding="utf-8")
        tmp.replace(p)
    prints = read_prints(recording)
    if old in prints:
        mine = prints.pop(old)
        if new in prints:   # two voices were one person
            mine = list(unit([a + b for a, b in zip(prints[new], mine)]))
        prints[new] = mine
        write_prints(recording, prints)
        remember(new, mine)
    n = notes.read(recording)
    if n:
        changed = False
        for kind in ("todos", "waiting"):
            for item in n.get(kind, []):
                if item.get("who") == old:
                    item["who"], changed = new, True
        if changed:
            notes.write(recording, n)
    return segs
