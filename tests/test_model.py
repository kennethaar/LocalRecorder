"""The speech model is picked from the language heard, not asked for."""
from localrecorder.transcribe import model_for, piece_rows


def test_parakeet_lines_split_where_people_pause():
    """A stretch of speech at 10 s: pieces with their start times, a space starting a word.
    The 1.8 s pause before "Bye" starts a new line; punctuation stays with its word."""
    stretch = (10.0, 13.0, [" Hel", "lo", ",", " there", ".", " Bye", "."], [0.0, 0.16, 0.32, 0.48, 0.64, 2.56, 2.72])
    assert piece_rows([stretch], "Me") == [
        "10.000\t10.720\tMe\tHello, there.",
        "12.560\t13.000\tMe\tBye.",
    ]


def test_english_gets_parakeet():
    assert model_for("en") == "parakeet-tdt-0.6b-v2"


def test_parakeet_keeps_the_space_before_a_dollar():
    """Parakeet says "$" after a bare space piece; its own text drops that space ("put$20")."""
    stretch = (0.0, 2.0, [" I", " put", " ", "$", "2", "0", "."], [0.0, 0.16, 0.4, 0.4, 0.48, 0.56, 0.64])
    assert piece_rows([stretch], "Others") == ["0.000\t2.000\tOthers\tI put $20."]


def test_any_other_language_gets_the_full_model():
    assert model_for("no") == "large-v3"
    assert model_for("de") == "large-v3"
