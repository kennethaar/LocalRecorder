"""One log for the app, the capture helper and the transcriber, as
`yyyy-MM-dd HH:mm:ss.fff [source] text`. Rotated at 1 MB to .1 .. .3."""
import datetime
import os
from pathlib import Path

from .paths import log_path

MAX_BYTES = 1_048_576
KEEP = 3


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
