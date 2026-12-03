"""The speech model is picked from the language heard, not asked for."""
from localrecorder.transcribe import model_for


def test_english_gets_the_fast_model():
    assert model_for("en") == "large-v3-turbo"


def test_any_other_language_gets_the_full_model():
    assert model_for("no") == "large-v3"
    assert model_for("de") == "large-v3"
