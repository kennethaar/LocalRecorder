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
    assert "Bookmark" in text and "Say you're recording" in text and "They agreed: Record" in text
    assert "Announce recording" not in text and "Click Tell others" not in text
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


PAGE = ROOT / "docs" / "welcome.html"


def _animations():
    """[[(op, words)]] per animation in the page: its script lines that have words."""
    import re
    page = PAGE.read_text(encoding="utf-8")
    out = []
    for script in re.findall(r"`([^`]*)`", page.split("const SCENES", 1)[1]):
        out.append([tuple(x.strip() for x in line.strip().split(" | ", 1))
                    for line in script.splitlines() if " | " in line and not line.strip().startswith("#")])
    return out


def test_the_first_start_page_plays_one_animation_per_how_slide():
    """localrecorder.cmd opens docs/welcome.html (issue 5, 2026-12-07): short animations, as
    GroupToDo shows what's new (2026-12-08), named as the slides. Not the first, the why: it
    said too much before anything was shown; the summary scene shows it (2026-12-08)."""
    anims = _animations()
    titles = [title for title, _ in _slides().values()]
    assert len(anims) == len(titles) - 1
    for anim, title in zip(anims, titles[1:]):
        caps = [w for op, w in anim if op == "cap"]
        assert [c.upper() for c in caps] == [title]
        assert any(op == "say" for op, _ in anim)


def test_the_page_says_why_to_tell_others_first():
    words = " ".join(w for anim in _animations() for _, w in anim)
    assert "against the law" in words
    assert "Tell others" in words and "They agreed: Record" in words


def test_the_page_and_the_slides_give_the_same_reason():
    slide = " ".join(_slides()[2][1])
    reason = slide[slide.index("Recording without"):]
    says = [w for op, w in _animations()[0] if op == "say"]
    assert reason in says and "rude everywhere" in reason


def test_the_page_shows_the_panel_as_it_asks_now():
    """One click (0.19.7): the panel says Say you're recording, ⧉ copies the notice, They
    agreed: Record records. No Tell others button any more."""
    from localrecorder import states
    first = _animations()[0]
    parts = [w for op, w in first if op.startswith("+")]
    assert states.SAY_IT in parts and "⧉" in parts and states.AGREED in parts
    assert "Tell others" not in parts


def test_the_summary_scene_shows_to_dos_and_waiting_fors():
    words = " ".join(w for anim in _animations() for _, w in anim)
    assert "To do" in words and "Waiting for" in words


def test_the_first_start_page_lets_you_play_and_go_on():
    page = PAGE.read_text(encoding="utf-8")
    for button in ('"▶ Play"', '"↻ Play again"', '"Next: "', '"Done"'):
        assert button in page, button
    # Play becomes a grey Play again after a round; Next stays big and blue (2026-12-08)
    assert 'class: "start again"' in page and "Replay" not in page


def test_done_asks_to_see_it_all_again():
    page = PAGE.read_text(encoding="utf-8")
    for words in ('"See it all again?"', '"↻ From the start"', '"No, thanks"'):
        assert words in page, words


def test_the_page_shows_no_bookmark_shortcut():
    words = " ".join(w for anim in _animations() for _, w in anim)
    assert "Ctrl+Alt+M" not in PAGE.read_text(encoding="utf-8") and "press the keys" not in words


def test_the_windows_launcher_opens_the_page_and_shows_its_address():
    cmd = (ROOT / "localrecorder.cmd").read_text(encoding="utf-8")
    assert "docs\welcome.html" in cmd and "cls" not in cmd   # no redrawn slides: they blinked


def test_the_windows_launcher_runs_pythonorgs_signed_python_not_uvs():
    """Smart App Control blocks unsigned programs, and uv's Python is not signed (2026-12-17).
    python.org's NuGet package is, by the Python Software Foundation: pinned, checksum-checked,
    and uv may not fetch a Python of its own."""
    import re
    cmd = (ROOT / "localrecorder.cmd").read_text(encoding="utf-8")
    assert "api.nuget.org/v3-flatcontainer/%PYPKG%/%PY_VERSION%/" in cmd
    for arch in ("AMD64", "ARM64"):
        assert re.search(r'set "PY_SHA_%s=[0-9a-f]{64}"' % arch, cmd), arch
    sync = next(line for line in cmd.splitlines() if line.startswith("set SYNC="))
    assert '--python "%PY%"' in sync and "--no-python-downloads" in sync
    assert "LocalRecorder.exe" not in cmd.replace("program\\LocalRecorder.exe,", "")
