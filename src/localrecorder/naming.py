"""Recording file names, the same scheme as the Windows app, so folders can be shared:

    <folder>/yyyy-MM-dd HHmmss - <meeting or Recording> - <8 hex>.partial.wav

while recording, then .wav, " - Incomplete.wav" or " - Recovered incomplete.wav". Once the
transcript is written it becomes the same name with .m4a (audio.py), which the Windows app
does not read.
"""
import datetime
import os
import re
from pathlib import Path

_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_NAME = re.compile(r"^(\d{4})-(\d\d)-(\d\d) (\d\d)(\d\d)(\d\d) - (.+) - ([0-9A-Fa-f]{8})$")
_KIND = re.compile(r" - (Recovered incomplete|Incomplete)$", re.I)


def clean_title(title: str) -> str:
    title = _BAD.sub(" ", title or "")
    title = " ".join(title.split()).strip(" .")[:60].strip(" .")
    return title or "Recording"


def new_recording(folder: Path, title: str = "", now: datetime.datetime | None = None) -> Path:
    now = now or datetime.datetime.now()
    rid = os.urandom(4).hex().upper()   # not secrets: it loads OpenSSL, a slow start on Windows
    return Path(folder) / ("%s - %s - %s.partial.wav" % (now.strftime("%Y-%m-%d %H%M%S"), clean_title(title), rid))


def final_path(partial: Path, kind: str) -> Path:
    """kind: Saved, Incomplete or Recovered."""
    base = str(partial)
    if base.endswith(".partial.wav"):
        base = base[: -len(".partial.wav")]
    elif base.endswith(".wav"):
        base = base[:-4]
    suffix = {"Saved": "", "Incomplete": " - Incomplete", "Recovered": " - Recovered incomplete"}[kind]
    return Path(base + suffix + ".wav")


def transcript_path(wav: Path, ext: str) -> Path:
    return Path(wav).with_suffix("." + ext)


def is_incomplete(wav: Path) -> bool:
    return bool(re.search(r" incomplete\.(wav|m4a)$", str(wav), re.I))


def recording_title(wav: Path) -> tuple[str, str]:
    """(name, when) for the windows. Any other file name is shown as it is, with no time."""
    base = _KIND.sub("", Path(wav).stem)
    m = _NAME.match(base)
    if not m:
        return base, ""
    try:
        t = datetime.datetime(*(int(m.group(i)) for i in range(1, 7)))
    except ValueError:
        return base, ""
    return m.group(7), t.strftime("%A %d %B %Y, %H:%M").replace(" 0", " ", 1)


def rename_recording(wav: Path, title: str) -> Path | None:
    """Gives a saved recording a new name. The time, the id and the incomplete note stay; the .txt
    and .srt follow it. Never overwrites a file. Returns the new path (the same one when nothing
    changed), or None when it cannot. Its marks, notes and voiceprints follow too."""
    wav = Path(wav)
    m = re.match(r"^(\d{4}-\d\d-\d\d \d{6}) - .+ - ([0-9A-Fa-f]{8})((?: - (?:Recovered incomplete|Incomplete))?)$", wav.stem, re.I)
    if not m:
        return None
    new = wav.with_name("%s - %s - %s%s%s" % (m.group(1), clean_title(title), m.group(2), m.group(3), wav.suffix))
    if new == wav:
        return wav
    if new.exists() or any(transcript_path(new, e).exists() for e in ("txt", "srt", "marks", "highlights", "notes", "mynotes", "voices")):
        return None
    try:
        wav.rename(new)
    except OSError:
        return None
    for e in ("txt", "srt", "marks", "highlights", "notes", "mynotes", "voices"):
        if transcript_path(wav, e).exists():
            try:
                transcript_path(wav, e).rename(transcript_path(new, e))
            except OSError:
                pass
    return new


def recordings(folder: Path) -> list[Path]:
    """Every finished recording in the folder, WAV or M4A."""
    from .audio import is_recording
    return [p for p in Path(folder).iterdir() if p.is_file() and is_recording(p)]


def recent_recordings(folder: Path, count: int = 10) -> list[Path]:
    try:
        files = recordings(folder)
    except OSError:
        return []
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:count]


def recorded_at(wav: Path) -> datetime.datetime | None:
    """When it was recorded, from its name; None for a name this app did not give."""
    m = _NAME.match(_KIND.sub("", Path(wav).stem))
    try:
        return datetime.datetime(*(int(m.group(i)) for i in range(1, 7))) if m else None
    except ValueError:
        return None


def by_time(folder: Path) -> list[tuple[Path, datetime.datetime | None]]:
    """Every recording with when it was made, newest first; those without a time last."""
    try:
        files = recordings(folder)
    except OSError:
        return []
    timed = [(p, recorded_at(p)) for p in files]
    return sorted(timed, key=lambda x: (x[1] is not None, x[1] or datetime.datetime.min, x[0].name), reverse=True)
