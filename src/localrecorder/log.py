"""One log for the app, the capture helper and the transcriber, as
`yyyy-MM-dd HH:mm:ss.fff [source] text`. Rotated at 1 MB to .1 .. .3."""
import datetime
import os
import re
from pathlib import Path

from .paths import log_path

MAX_BYTES = 1_048_576
KEEP = 3


def utf8_stdio() -> None:
    """A helper talks to the app in UTF-8 on every OS, as child.py writes and reads, even when
    started without child.env()'s PYTHONUTF8 (a path with ø, 2026-12-07)."""
    import sys
    for s in (sys.stdin, sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError, OSError):
            pass


def rotate(path: Path, max_bytes: int = MAX_BYTES, keep: int = KEEP) -> None:
    try:
        if path.stat().st_size < max_bytes:
            return
    except OSError:
        return
    for i in range(keep, 0, -1):
        older = path.with_suffix(".%d.log" % i)
        newer = path.with_suffix(".%d.log" % (i - 1)) if i > 1 else path
        try:
            os.replace(newer, older)
        except OSError:
            pass


_TITLE = re.compile(r"(\d{4}-\d\d-\d\d \d{6}) - .+? - ([0-9A-Fa-f]{8})")   # naming.py's scheme
_LEFT_OUT = re.compile(r"(Left out \([^)]*\) \w+:) .*")                       # notes.py: words of the call
_RENAME = re.compile(r"((?:Rename|rename) to )'[^']*'")
_QUOTED = re.compile(r'"[^"\n]*"')


def redact(text: str, home: str, recordings: str, app: str, user: str, devices=()) -> str:
    """The log, safe to share in a bug report: no words from a call, no meeting names, no
    device names, and paths shortened to <recordings>, <app> and ~. One line for each line."""
    def path(t, p, to):
        for form in {p, p.replace("\\", "/")}:
            if form:
                t = re.sub(re.escape(form), lambda _: to, t, flags=re.I)
        return t

    for i, d in enumerate(sorted({d for d in devices if d}, key=len, reverse=True), 1):
        text = text.replace(d, "<device %d>" % i)
    text = _LEFT_OUT.sub(r"\1 <text>", text)
    text = _RENAME.sub(r"\1'<title>'", text)
    text = _QUOTED.sub('"<text>"', text)
    text = _TITLE.sub(r"\1 - <title> - \2", text)
    for p, to in sorted(((recordings, "<recordings>"), (app, "<app>"), (home, "~")), key=lambda x: -len(x[0] or "")):
        text = path(text, p or "", to)
    if user and len(user) >= 3:
        text = re.sub(r"\b%s\b" % re.escape(user), "<user>", text, flags=re.I)
    return text


def write(text: str, source: str = "app", path: Path | None = None) -> None:
    path = path or log_path()
    rotate(path)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    line = "%s [%s] %s\n" % (stamp, source, " ".join(str(text).split()))
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass
