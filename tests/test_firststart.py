"""The slides the launcher's window shows while the first start gets Python and the libraries."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SLIDES = ROOT / "src" / "localrecorder" / "firststart.txt"


def _slides():
    """{number: (title, [lines])} from the file both launchers read."""
    out = {}
    for row in SLIDES.read_text(encoding="utf-8").splitlines():
        if not row or row.startswith("#"):
            continue
        key, text = row.split("|", 1)
        n = int(key.rstrip("t"))
        title, body = out.setdefault(n, ("", []))
        out[n] = (text, body) if key.endswith("t") else (title, body + [text])
    return out


def test_slides_start_with_why_then_how():
    titles = [t for t, _ in _slides().values()]
    assert titles[0] == "YOUR CALLS, SUMMARIZED AND WRITTEN DOWN"
    why = " ".join(_slides()[1][1])
    order = ["summary", "to-dos", "wait for", "bookmarks", "transcript", "no cloud"]   # what it does, then local
    assert [why.index(w) for w in order] == sorted(why.index(w) for w in order)
    assert titles[1] == "TELL OTHERS, THEN RECORD" and "ASK FIRST" not in titles
    assert "IT STARTS BY ITSELF" not in titles   # it asks first (2026-12-05)


def test_the_slides_say_each_thing_once():
    """Krug (2026-12-05): each fact on one slide, where it is needed."""
    bodies = [" ".join(b) for _, b in _slides().values()]
    for fact in ("to-dos", "wait for", "transcript", "They agreed", "against the law", "PC"):
        assert sum(fact in b for b in bodies) == 1, fact
    assert sum(" ".join(bodies).count(w) for w in ("On your PC", "no cloud")) == 2   # once each, together
    assert "against the law" in bodies[1]   # the reason, where you ask


def test_the_slides_use_the_panels_words():
    text = " ".join(" ".join(body) for _, body in _slides().values())
    assert "Bookmark" in text and "Tell others" in text and "Announce recording" not in text
    assert "Mark this" not in text and "Tell the others" not in text


def test_every_slide_has_a_title_and_fits_a_small_terminal():
    slides = _slides()
    assert list(slides) == list(range(1, len(slides) + 1))
    for title, body in slides.values():
        assert title and body
        assert all(len(line) <= 52 for line in [title] + body)
    last = [r for r in SLIDES.read_text(encoding="utf-8").splitlines() if r and not r.startswith("#")][-1]
    assert not last.split("|")[0].endswith("t")     # the launchers count slides by the last row


@pytest.mark.skipif(sys.platform == "win32", reason="the bash launcher")
def test_first_start_in_a_terminal_shows_the_slides(tmp_path):
    import pty
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "uv").write_text('#!/bin/sh\nsleep 2\nmkdir -p "$UV_PROJECT_ENVIRONMENT/bin"\n'
                             'printf "#!/bin/sh\\nexit 0\\n" > "$UV_PROJECT_ENVIRONMENT/bin/python"\n'
                             'chmod +x "$UV_PROJECT_ENVIRONMENT/bin/python"\n')
    (fake / "uv").chmod(0o755)
    env = dict(os.environ, PATH="%s:%s" % (fake, os.environ["PATH"]), LOCALRECORDER_HOME=str(tmp_path / "home"))
    master, slave = pty.openpty()
    p = subprocess.Popen([str(ROOT / "localrecorder")], stdout=slave, stderr=slave, stdin=subprocess.DEVNULL, env=env)
    os.close(slave)
    out = b""
    while True:
        try:
            chunk = os.read(master, 4096)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
    assert p.wait(timeout=30) == 0
    text = out.decode()
    assert _slides()[1][0] in text                  # the first slide's title, as the file has it
    assert "1 of %d" % len(_slides()) in text
    assert "This window closes by itself." in text
