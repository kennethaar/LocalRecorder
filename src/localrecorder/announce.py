"""The notice Copy notice copies for the meeting chat: one per language, editable in
Settings. Built in for English (states.TELL_NOTICE) and the languages in notices.txt, which
contributors change without touching code. Any other language gets one written by the local
AI (the summary's llama-server) the first time a call is heard in it. Never during a
recording: the notice is ready before the call.

announce.json in the app's folder: {"notes": {language: text}, "heard": [language, ...]}, the
notices changed or written, and the languages of the last calls transcribed, newest last.
"""
import functools
import json
import os
from collections import Counter
from pathlib import Path

from . import paths

RECENT = 5   # the calls that decide which language is suggested
# Whisper's codes: (the name shown, the name the model is asked to write in)
NAMES = {
    "en": ("English", "English"), "sv": ("Svenska", "Swedish"), "no": ("Norsk", "Norwegian"),
    "nn": ("Nynorsk", "Norwegian Nynorsk"), "da": ("Dansk", "Danish"), "fi": ("Suomi", "Finnish"),
    "de": ("Deutsch", "German"), "fr": ("Français", "French"), "es": ("Español", "Spanish"),
    "it": ("Italiano", "Italian"), "nl": ("Nederlands", "Dutch"), "pt": ("Português", "Portuguese"),
    "pl": ("Polski", "Polish"), "is": ("Íslenska", "Icelandic"), "et": ("Eesti", "Estonian"),
    "lv": ("Latviešu", "Latvian"), "lt": ("Lietuvių", "Lithuanian"), "cs": ("Čeština", "Czech"),
    "uk": ("Українська", "Ukrainian"), "ru": ("Русский", "Russian"), "tr": ("Türkçe", "Turkish"),
    "ja": ("日本語", "Japanese"), "zh": ("中文", "Chinese"), "ko": ("한국어", "Korean"),
}
TRANSLATE = ("Translate the user's note into %s. It is pasted in a meeting chat to tell the others the "
             "meeting is recorded. Keep its meaning, the first person and the friendly tone. "
             "Reply with the translation only.")


def name(lang: str) -> str:
    return NAMES.get(lang, (lang,))[0]


def _path():
    return paths.app_dir() / "announce.json"


def _load():
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    notes = d.get("notes") if isinstance(d.get("notes"), dict) else {}
    heard = d.get("heard") if isinstance(d.get("heard"), list) else []
    return {"notes": notes, "heard": [h for h in heard if isinstance(h, str)][-RECENT:]}


def _save(d):
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, _path())


@functools.cache
def _built_in():
    out = {}
    for line in Path(__file__).with_name("notices.txt").read_text(encoding="utf-8").splitlines():
        code, _, text = line.partition("|")
        if text.strip() and not line.startswith("#"):
            out[code.strip()] = text.strip()
    return out


def builtin(lang: str):
    """The notice that comes with the app in lang, or None."""
    if lang == "en":
        from .states import TELL_NOTICE
        return TELL_NOTICE
    return _built_in().get(lang)


def note(lang: str):
    """The notice in lang, or None when there is none in it yet."""
    return _load()["notes"].get(lang) or builtin(lang)


def set_note(lang: str, text: str) -> None:
    """An empty notice takes it away; a built-in one then comes back."""
    d = _load()
    text = (text or "").strip()
    if text and text != builtin(lang):
        d["notes"][lang] = text
    else:
        d["notes"].pop(lang, None)
    _save(d)


def heard(lang: str) -> None:
    """A call was transcribed in lang."""
    if lang:
        d = _load()
        d["heard"] = (d["heard"] + [lang])[-RECENT:]
        _save(d)


def suggested(system: str) -> str:
    """The language of most of the last calls that has a note; with no calls yet, the
    computer's language if it has one; else English."""
    d = _load()
    has = lambda lang: bool(d["notes"].get(lang) or builtin(lang))
    if d["heard"]:
        counts = Counter(lang for lang in d["heard"] if has(lang))
        newest = {lang: i for i, lang in enumerate(d["heard"])}
        return max(counts, key=lambda lang: (counts[lang], newest[lang])) if counts else "en"
    return system if has(system) else "en"


def current(system: str) -> str:
    """The note to copy now."""
    return note(suggested(system))


def wanted():
    """The language of a recent call that has no notice yet, newest first: the local AI writes it."""
    d = _load()
    return next((lang for lang in reversed(d["heard"]) if not d["notes"].get(lang) and not builtin(lang)), None)


def languages(system: str) -> list:
    """Offered in Settings: English, those with a note, those heard, the computer's."""
    d = _load()
    out = []
    for lang in ["en"] + list(d["notes"]) + list(reversed(d["heard"])) + [system]:
        if lang and lang not in out:
            out.append(lang)
    return out


def translate(ask, text: str, lang: str) -> str:
    """ask: notes.Server.ask. The note in lang, written by the local AI."""
    reply = ask(TRANSLATE % NAMES.get(lang, (lang, lang))[1], text, 400)
    return reply.strip().strip('"“”').strip()
