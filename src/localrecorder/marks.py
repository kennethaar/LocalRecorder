"""Marks: moments the user marked while recording (Bookmark on the panel, or Ctrl+Alt+M); the file keeps its .marks name.

Kept beside the recording as <name>.marks, one time in seconds from the start of that file per
line, so it follows a rename like the transcripts do. Written when the recording is saved."""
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
    if seconds:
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
