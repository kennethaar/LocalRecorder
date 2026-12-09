"""Names and words: the user's list of names and words their calls use (Settings, mockup B,
2026-12-09), one per line in words.txt in the app's folder.

The speech model (Whisper) is given them as its prompt, so the transcript spells them that way:
while recording (live.py) and after Stop (transcribe.py), with the recording's title. Whisper
reads only the last 223 tokens of a prompt and drops the rest without a word; measured with its
tokenizer, names like these take about 2.6 characters a token, so the words are kept to
WORDS_LIMIT characters, first lines first, and Settings says when some are left out. Parakeet
(English) takes no prompt. The summary helper (notes.py) is told the whole list.
"""
from . import paths, states

WORDS_LIMIT = 420   # characters of words: about 160 tokens
TITLE_LIMIT = 80
LIMIT = WORDS_LIMIT + 2 + TITLE_LIMIT


def path():
    return paths.app_dir() / "words.txt"


def load() -> list:
    try:
        text = path().read_text(encoding="utf-8")
    except OSError:
        return []
    return [w.strip() for w in text.splitlines() if w.strip()]


def save(text) -> None:
    lines = [w.strip() for w in text.splitlines() if w.strip()]
    tmp = path().with_suffix(".tmp")
    tmp.write_text("".join(w + "\n" for w in lines), encoding="utf-8")
    tmp.replace(path())


def _kept(ws):
    out, size = [], 0
    for w in ws:
        size += len(w) + 2
        if size > WORDS_LIMIT + 2:
            break
        out.append(w)
    return out


def prompt(title="") -> str:
    """What the speech model is told: the words that fit, then the title."""
    ws = ", ".join(_kept(load()))
    title = title.strip()[:TITLE_LIMIT]
    return ". ".join(p for p in (ws, title) if p)


def note() -> str:
    """Under the list: said only when some lines are left out."""
    ws = load()
    return states.WORDS_TOO_LONG if len(_kept(ws)) < len(ws) else ""


def spelled() -> str:
    """For the summary helper: every word, as the user spells it."""
    ws = load()
    return ("These names and words are used in the calls; spell them exactly so: %s." % ", ".join(ws)) if ws else ""
