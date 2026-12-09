"""Whisper writes subtitle credits it learned from films ("Teksting av Nicolai Winther") over
silence and noise. They must not reach the transcript; real speech must."""
from types import SimpleNamespace

from localrecorder import transcribe


def seg(text, start=1.0, end=3.0, no_speech=0.0, logprob=-0.2):
    return SimpleNamespace(start=start, end=end, text=text, words=None,
                           no_speech_prob=no_speech, avg_logprob=logprob)


def texts(rows):
    return [r.split("\t", 3)[3] for r in rows]


def test_subtitle_credits_are_left_out():
    credits = [" Teksting av Nicolai Winther", " Teksting av Nicolai Winther.",
               " Tekst: Nicolai Winther", " Tekstet av Nicolai Winther",
               " Undertekster av Amara.org-fellesskapet",
               " Subtitles by the Amara.org community", " Teksting: NRK"]
    rows = transcribe.rows_of([seg(c) for c in credits] + [seg(" Vi sees på mandag.")], "Others")
    assert texts(rows) == ["Vi sees på mandag."]


def test_speech_that_mentions_subtitles_is_kept():
    said = [" Teksting av filmen tok oss tre uker, og Nicolai Winther gjorde det meste.",
            " Kan du sende teksting av møtet?"]
    assert texts(transcribe.rows_of([seg(s) for s in said], "Me")) == [s.strip() for s in said]


def test_unsure_text_over_no_speech_is_left_out():
    rows = transcribe.rows_of([seg(" Takk for at du så på.", no_speech=0.9, logprob=-1.4),
                               seg(" Ja, det stemmer.", no_speech=0.9, logprob=-0.3)], "Others")
    assert texts(rows) == ["Ja, det stemmer."]
