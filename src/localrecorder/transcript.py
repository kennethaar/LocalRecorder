"""From the transcriber's rows (start<TAB>end<TAB>speaker<TAB>text) to the .txt and .srt next to
the recording, and the echo of Others taken out of Me. Pure functions: no models, no Qt."""
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from .naming import recordings as naming_recordings, transcript_path

# Seconds an echo line may start or end away from what others said. An echo is heard at the
# same moment, so the lines must overlap; the slack covers Whisper's timing. The Windows app
# used 2 s because WhisperX lines were long; that deleted the user's own words when they
# repeated what was just said ("send the budget report").
ECHO_WINDOW = 0.5


@dataclass
class Segment:
    start: float
    end: float
    speaker: str
    text: str

    def row(self) -> str:
        return "%.3f\t%.3f\t%s\t%s" % (self.start, self.end, self.speaker, self.text)


def parse_rows(rows) -> list[Segment]:
    out = []
    for r in rows:
        f = r.rstrip("\r\n").split("\t", 3)
        if len(f) != 4:
            continue
        try:
            out.append(Segment(float(f[0]), float(f[1]), f[2], f[3]))
        except ValueError:
            continue
    return out


def _norm(word):
    return re.sub(r"[\W_]+", "", word.lower())


def remove_echo(rows: list[str]) -> list[str]:
    """Leaves out of Me the words that echo what Others said at the same moment.

    With the call on speakers, the microphone hears the other side too. Others is a clean copy of
    what the PC played, so a run of three or more words in a Me line that matches an Others line
    nearby in time is echo, and so is a whole short Others line ("Good."). Two words are not
    enough: pairs like "it is" are too common. Up to three words between two echo runs are echo
    heard a little wrong. Others is never changed; a Me line with nothing left is left out.
    """
    segs = parse_rows(rows)
    others = []
    for s in segs:
        if s.speaker == "Others":
            words = [w for w in (_norm(t) for t in s.text.split()) if w]
            if words:
                others.append((s.start, s.end, words))
    result = []
    for r, s in zip(rows, segs):
        if s.speaker != "Me":
            result.append(r)
            continue
        tokens = s.text.split()
        index = [i for i, t in enumerate(tokens) if _norm(t)]
        words = [_norm(tokens[i]) for i in index]
        echo = [False] * len(words)
        for o_start, o_end, o_words in others:
            if o_start > s.end + ECHO_WINDOW or o_end < s.start - ECHO_WINDOW:
                continue
            runs = [(a, b, n) for a, b, n in SequenceMatcher(None, words, o_words, autojunk=False).get_matching_blocks()
                    if n >= 3 or (n and n == len(o_words))]
            for a, _, n in runs:
                echo[a:a + n] = [True] * n
            for (a1, b1, s1), (a2, b2, _) in zip(runs, runs[1:]):
                if a2 - (a1 + s1) <= 3 and b2 - (b1 + s1) <= 3:
                    echo[a1 + s1:a2] = [True] * (a2 - a1 - s1)
        if not any(echo):
            result.append(r)
            continue
        drop = {index[k] for k, e in enumerate(echo) if e}
        kept = [t for i, t in enumerate(tokens) if i not in drop]
        if any(_norm(t) for t in kept):
            result.append(Segment(s.start, s.end, s.speaker, " ".join(kept)).row())
    return result


def clock(seconds: float, with_ms: bool) -> str:
    ms = round(seconds * 1000)
    t = "%02d:%02d:%02d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60)
    return t + (",%03d" % (ms % 1000)) if with_ms else t


def _sorted(segs):
    return sorted(segs, key=lambda s: s.start)   # stable


def text(segs: list[Segment]) -> str:
    """In time order; lines in a row from the same person become one turn. A pause of 2 s or more
    in a turn starts a new paragraph with its own time."""
    out, speaker, last = "", None, 0.0
    for s in _sorted(segs):
        if s.speaker != speaker:
            out += ("\n\n" if out else "") + "[%s] %s: %s" % (clock(s.start, False), s.speaker, s.text)
        elif s.start - last >= 2:
            out += "\n\n[%s] %s" % (clock(s.start, False), s.text)
        else:
            out += " " + s.text
        speaker, last = s.speaker, s.end
    return out + "\n" if out else "No speech was found in this recording.\n"


def subtitles(segs: list[Segment]) -> str:
    blocks = []
    for i, s in enumerate(_sorted(segs), 1):
        blocks.append("%d\n%s --> %s\n%s: %s\n" % (i, clock(s.start, True), clock(s.end, True), s.speaker, s.text))
    return "\n".join(blocks)


def write(wav: Path, tsv: Path) -> Path:
    """Writes <recording>.txt and .srt from the transcriber's rows. Returns the .txt. The voices'
    prints the transcriber left beside the rows (<tsv>.voices) go beside the recording; a new
    transcript without them leaves none of the old ones."""
    segs = parse_rows(Path(tsv).read_text(encoding="utf-8").splitlines())
    for ext, body in (("txt", text(segs)), ("srt", subtitles(segs))):
        p = transcript_path(wav, ext)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(body, encoding="utf-8")
        tmp.replace(p)
    prints = Path(str(tsv) + ".voices")
    if prints.exists():   # written, not moved: the work folder may be on another disk
        p = transcript_path(wav, "voices")
        tmp = p.with_suffix(".voices.tmp")
        tmp.write_text(prints.read_text(encoding="utf-8"), encoding="utf-8")
        tmp.replace(p)
        prints.unlink()
    else:
        transcript_path(wav, "voices").unlink(missing_ok=True)
    return transcript_path(wav, "txt")


_SRT_TIME = re.compile(r"(\d+):(\d\d):(\d\d),(\d{3})\s*-->\s*(\d+):(\d\d):(\d\d),(\d{3})")


def parse_srt(text: str) -> list[Segment]:
    """The .srt this app wrote, back as lines with time and speaker, for the transcript player.
    The .srt is kept beside every transcript; the transcriber's rows are not."""
    segs = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = block.split("\n")
        for i, line in enumerate(lines):
            m = _SRT_TIME.match(line.strip())
            if m:
                g = [int(x) for x in m.groups()]
                start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
                end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
                body = " ".join(lines[i + 1:]).strip()
                speaker, _, said = body.partition(": ")
                if not said:
                    speaker, said = "", body
                segs.append(Segment(start, end, speaker, said))
                break
    return _sorted(segs)


def line_at(segs: list[Segment], seconds: float) -> int:
    """The line playing at seconds: the last one that has started. In a pause the line before
    stays lit; before the first word, the first line."""
    if not segs:
        return -1
    found = 0
    for i, s in enumerate(segs):
        if s.start <= seconds:
            found = i
        else:
            break
    return found


def _query_words(query: str) -> list[str]:
    return re.findall(r"\w+", query.casefold())


def find(segs: list[Segment], query: str) -> list[int]:
    """The lines that have every word of the query, in any order and case. Punctuation is
    ignored, so "budget report" finds "budget, report"; part of a word counts ("budget" finds
    "budgets")."""
    words = _query_words(query)
    if not words:
        return []
    return [i for i, s in enumerate(segs) if all(w in s.text.casefold() for w in words)]


def mark(text: str, query: str, start: str = "<mark>", end: str = "</mark>") -> str:
    """text as rich text, with every query word marked and everything else escaped."""
    words = _query_words(query)
    spans = []
    for w in words:
        spans += [(m.start(), m.end()) for m in re.finditer(re.escape(w), text, re.IGNORECASE)]
    spans.sort()
    out, at = [], 0
    for a, b in spans:
        if b <= at:
            continue
        a = max(a, at)
        out.append(_html(text[at:a]) + start + _html(text[a:b]) + end)
        at = b
    out.append(_html(text[at:]))
    return "".join(out)


def _html(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@dataclass
class MeetingHits:
    wav: Path
    lines: list   # [(line index in the transcript, Segment)]


_cache: dict = {}   # .srt path -> (mtime, segments, folded lines, folded whole), so typing does not reread every file


def _load(srt: Path):
    """The transcript's lines, and the same case-folded (each line, and all in one string, so a
    file without every word is skipped at once). None if it cannot be read."""
    try:
        mtime = srt.stat().st_mtime
    except OSError:
        return None
    hit = _cache.get(srt)
    if hit and hit[0] == mtime:
        return hit
    try:
        segs = parse_srt(srt.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        segs = []
    folded = [s.text.casefold() for s in segs]
    hit = _cache[srt] = (mtime, segs, folded, "\n".join(folded))
    return hit


def _segments(srt: Path) -> list[Segment]:
    hit = _load(srt)
    return hit[1] if hit else []


def search_folder(folder: Path, query: str) -> list[MeetingHits]:
    """Every transcript in the folder with lines that match, newest meeting first (file names
    start with the date and time)."""
    words = _query_words(query)
    if not words:
        return []
    out, loaded = [], len(_cache)
    try:
        found_files = naming_recordings(folder)
    except OSError:
        return []
    for wav in sorted(found_files, key=lambda p: p.name, reverse=True):
        if len(_cache) - loaded >= 50:
            _freeze()
            loaded = len(_cache)
        hit = _load(transcript_path(wav, "srt"))
        if hit is None:
            continue
        _, segs, folded, whole = hit
        if not all(w in whole for w in words):
            continue
        found = [i for i, t in enumerate(folded) if all(w in t for w in words)]
        if found:
            out.append(MeetingHits(wav, [(i, segs[i]) for i in found]))
    if len(_cache) != loaded:
        _freeze()
    return out


def _freeze():
    """The cache is kept for the app's life: a thousand meetings are a million objects, and
    every full garbage collection, which holds every thread, walked them all (0.2 s, the windows
    frozen). Frozen, collections skip them."""
    import gc
    gc.freeze()
