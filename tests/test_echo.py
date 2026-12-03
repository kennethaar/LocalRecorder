"""Me leaves out the echo of what Others said: with the call on speakers the microphone hears
the other side too. Cases carried over from the Windows app's EchoTest (#27)."""
import pytest

from localrecorder.transcript import remove_echo


def row(start, end, speaker, text):
    return "%.3f\t%.3f\t%s\t%s" % (start, end, speaker, text)


def me_lines(rows):
    return [r.split("\t")[3] for r in rows if r.split("\t")[2] == "Me"]


cases = [
    # name, Others rows, Me rows, the Me text expected afterwards
    ("echo before own words",
     [row(16.0, 18.5, "Others", "Shall we take it now, if that suits you?"), row(19.0, 19.4, "Others", "Good.")],
     [row(16.2, 19.6, "Me", "Shall we take it now, if that suits you? Yes. Good.")],
     ["Yes."]),
    ("echo heard a little wrong, own words after it",
     [row(26.0, 30.0, "Others", "Yes, but that is good, we have noticed it too.")],
     [row(26.1, 31.0, "Me", "Yes, but that is good we noticed it too, you know.")],
     ["you know."]),
    ("echo with a few words heard wrong in the middle",
     [row(40.0, 44.0, "Others", "We sent out the wrong word in the mail yesterday.")],
     [row(40.2, 45.0, "Me", "We sent out the long bird in the mail yesterday. Right.")],
     ["Right."]),
    ("a line that is only echo is left out",
     [row(59.0, 60.0, "Others", "What do you mean?")],
     [row(58.0, 61.0, "Me", "What do you mean?")],
     []),
    ("the same words much later are the user's own",
     [row(100.0, 102.0, "Others", "The budget is fine.")],
     [row(300.0, 302.0, "Me", "The budget is fine.")],
     ["The budget is fine."]),
    ("one shared word in a longer line is not echo",
     [row(70.0, 72.0, "Others", "Yes, let us go on.")],
     [row(70.5, 72.5, "Me", "Yes, I agree.")],
     ["Yes, I agree."]),
    ("two common words in a row are not echo",
     [row(80.0, 83.0, "Others", "It was there yesterday, I think.")],
     [row(80.5, 83.5, "Me", "So it was not ready yet.")],
     ["So it was not ready yet."]),
    ("letters and words in other languages are compared too",
     [row(10.0, 12.0, "Others", "Det er jo en kjent sak, så vi går videre.")],
     [row(10.1, 13.0, "Me", "Det er jo en kjent sak så vi går videre. Ja.")],
     ["Ja."]),
    ("repeating what others said, after they finished, is the user's own words",
     [row(0.66, 4.28, "Others", "Hi, thanks for joining. Can you send the budget report by Friday?")],
     [row(6.10, 9.96, "Me", "Yes, I will send the budget report on Thursday morning.")],
     ["Yes, I will send the budget report on Thursday morning."]),
]


@pytest.mark.parametrize("name,others,me,expected", cases, ids=[c[0] for c in cases])
def test_echo(name, others, me, expected):
    rows = remove_echo(others + me)
    assert me_lines(rows) == expected
    assert [r for r in rows if "\tOthers\t" in r] == others
