"""Marks: moments the user marked (Bookmark on the panel, Ctrl+Alt+M, or Bookmark in the
transcript window); the file keeps its .marks name. And highlights: stretches of lines picked
in the transcript window, each named by the local AI.

Kept beside the recording as <name>.marks, one time in seconds from the start of that file per
line, so it follows a rename like the transcripts do. Written when the recording is saved.
Highlights are <name>.highlights, JSON: [{"from": s, "to": s, "title": ""}], from the first
line's start to the last line's end; title is "" until the AI has named it."""
import json
from pathlib import Path


def path(recording) -> Path:
    return Path(recording).with_suffix(".marks")


def read(recording) -> list[float]:
    try:
        lines = path(recording).read_text(encoding="utf-8").split()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(float(line))
        except ValueError:
            pass
    return sorted(out)


def write(recording, seconds) -> None:
    if seconds or path(recording).exists():   # the last one removed: an empty file
        path(recording).write_text("".join("%.1f\n" % s for s in sorted(seconds)), encoding="utf-8")


LATE = 10.0   # s: a mark pressed this long after a line ended still belongs to it


def place(pressed, segs) -> float:
    """Where a mark pressed at `pressed` shows: the start of the latest line, on either side,
    that was still being said or ended at most LATE s before. People press after hearing the
    thing they want; else where it was pressed."""
    near = [s.start for s in segs if s.start <= pressed and pressed - s.end <= LATE]
    return max(near) if near else pressed


def snap(seconds, segs) -> float:
    """The line start nearest to seconds."""
    return min((s.start for s in segs), key=lambda t: abs(t - seconds), default=seconds)


def step(seconds, segs, direction) -> float:
    """The line start one line before (-1) or after (+1) the one nearest to seconds."""
    starts = sorted({s.start for s in segs})
    if not starts:
        return seconds
    i = starts.index(snap(seconds, segs)) + direction
    return starts[max(0, min(len(starts) - 1, i))]


def snap_end(seconds, segs) -> float:
    """The line end nearest to seconds."""
    return min((s.end for s in segs), key=lambda t: abs(t - seconds), default=seconds)


def highlights_path(recording) -> Path:
    return Path(recording).with_suffix(".highlights")


def read_highlights(recording) -> list[dict]:
    try:
        items = json.loads(highlights_path(recording).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = [{"from": float(h["from"]), "to": float(h["to"]), "title": str(h.get("title", ""))}
           for h in items if isinstance(h, dict) and "from" in h and "to" in h]
    return sorted(out, key=lambda h: h["from"])


def write_highlights(recording, items) -> None:
    items = sorted(({"from": h["from"], "to": h["to"], "title": h.get("title", "")} for h in items), key=lambda h: h["from"])
    if items or highlights_path(recording).exists():
        tmp = highlights_path(recording).with_suffix(".highlights.tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        tmp.replace(highlights_path(recording))


def set_highlight_title(recording, start, end, title) -> bool:
    """The AI's name for the highlight from start to end, if it is still there unnamed."""
    items = read_highlights(recording)
    for h in items:
        if h["from"] == start and h["to"] == end and not h["title"]:
            h["title"] = title
            write_highlights(recording, items)
            return True
    return False
