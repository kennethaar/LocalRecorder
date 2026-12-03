"""Once a week the app asks GitHub for the newest version, and says so once when there is one."""
from localrecorder import states, update

DAY = 24 * 3600
PYPROJECT = '[project]\nname = "localrecorder"\nversion = "0.8.0"\n'


def test_a_new_version_is_told_once():
    asked = []
    fetch = lambda url: asked.append(url) or PYPROJECT
    assert update.check(now=10 * DAY, current="0.7.0", fetch=fetch) == "0.8.0"
    assert update.check(now=20 * DAY, current="0.7.0", fetch=fetch) == ""      # already told
    assert len(asked) == 2


def test_it_asks_at_most_once_a_week():
    asked = []
    fetch = lambda url: asked.append(url) or PYPROJECT.replace("0.8.0", "0.7.0")
    update.check(now=10 * DAY, current="0.7.0", fetch=fetch)
    update.check(now=16 * DAY, current="0.7.0", fetch=fetch)
    assert len(asked) == 1
    update.check(now=17 * DAY + 1, current="0.7.0", fetch=fetch)
    assert len(asked) == 2


def test_the_same_or_an_older_version_is_not_news():
    assert update.check(now=10 * DAY, current="0.10.0", fetch=lambda url: PYPROJECT) == ""


def test_no_internet_is_quiet():
    def fail(url):
        raise OSError("offline")
    assert update.check(now=10 * DAY, current="0.7.0", fetch=fail) == ""


def test_the_message_says_what_to_do():
    assert states.update_message("0.8.0") == "Version 0.8.0 is out. Click to get it."
