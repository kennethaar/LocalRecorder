"""Marks: moments the user marked while recording (Mark this on the panel, or Ctrl+Alt+M).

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
