"""The notice Copy notice copies: built in for some languages, editable, the right one suggested."""
from localrecorder import announce, states


def test_the_note_is_the_english_default_until_changed_and_empty_brings_it_back():
    assert announce.note("en") == states.TELL_NOTICE
    announce.set_note("en", "  I record this call.  ")
    assert announce.note("en") == "I record this call."
    announce.set_note("en", "")
    assert announce.note("en") == states.TELL_NOTICE


def test_a_language_has_no_note_until_one_is_written():
    assert announce.note("fr") is None
    announce.set_note("fr", "J'enregistre.")
    assert announce.note("fr") == "J'enregistre."
    announce.set_note("fr", "")
    assert announce.note("fr") is None


def test_english_and_nine_northern_languages_come_built_in():
    for lang in ("sv", "no", "da", "fi", "is", "et", "lv", "lt", "de"):
        assert announce.note(lang) and announce.note(lang) != states.TELL_NOTICE
    assert "spelar in" in announce.note("sv")


def test_a_changed_built_in_notice_comes_back_when_emptied():
    announce.set_note("sv", "Jag spelar in.")
    assert announce.note("sv") == "Jag spelar in."
    announce.set_note("sv", "")
    assert announce.note("sv") == announce.builtin("sv")


def test_every_line_of_notices_txt_is_a_known_language_once():
    from pathlib import Path
    lines = [line for line in (Path(announce.__file__).with_name("notices.txt")).read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.startswith("#")]
    codes = [line.split("|")[0] for line in lines]
    assert len(codes) == len(set(codes)) and all(c in announce.NAMES and c != "en" for c in codes)


def test_it_suggests_the_language_most_of_the_last_calls_were_in():
    announce.set_note("sv", "Jag spelar in.")
    for lang in ("sv", "en", "sv"):
        announce.heard(lang)
    assert announce.suggested("en") == "sv"
    assert announce.current("en") == "Jag spelar in."


def test_a_language_without_a_note_is_not_suggested():
    for lang in ("fr", "fr", "en"):
        announce.heard(lang)
    assert announce.suggested("en") == "en"


def test_with_no_calls_yet_it_suggests_the_computers_language():
    assert announce.suggested("sv") == "sv"
    assert announce.suggested("fr") == "en"


def test_only_the_last_five_calls_count():
    announce.set_note("sv", "Jag spelar in.")
    for lang in ("sv",) * 4 + ("en",) * 5:
        announce.heard(lang)
    assert announce.suggested("en") == "en"


def test_a_language_heard_without_a_note_is_the_one_to_write():
    assert announce.wanted() is None
    announce.heard("fr")
    announce.heard("sv")   # built in: nothing to write
    announce.heard("en")
    assert announce.wanted() == "fr"
    announce.set_note("fr", "J'enregistre.")
    assert announce.wanted() is None


def test_languages_offered_are_english_those_with_notes_and_those_heard():
    announce.set_note("de", "Ich nehme auf.")
    announce.heard("sv")
    assert announce.languages("fi") == ["en", "de", "sv", "fi"]
    assert announce.name("sv") == "Svenska" and announce.name("xx") == "xx"


def test_the_local_ai_writes_the_note_in_the_language_asked():
    asked = []

    def ask(system, user, max_tokens, schema=None):
        asked.append((system, user))
        return '  "Jag spelar in det här mötet."\n'
    assert announce.translate(ask, "I'm recording this meeting.", "sv") == "Jag spelar in det här mötet."
    system, user = asked[0]
    assert "Swedish" in system and user == "I'm recording this meeting."
