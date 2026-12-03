"""Is there a new version? Once a week the app reads the version in pyproject.toml on GitHub
(nothing is sent but the request itself) and says so once per new version. The last check and
the last version told are kept in update.json beside the app's other files, not in settings.ini,
which stays the same as the Windows app's."""
import json
import re
import time

from .paths import app_dir

URL = "https://raw.githubusercontent.com/kennethaar/LocalRecorder/main/pyproject.toml"
PAGE = "https://github.com/kennethaar/LocalRecorder"
WEEK = 7 * 24 * 3600


def _fetch(url):
    from urllib.request import Request, urlopen
    with urlopen(Request(url, headers={"User-Agent": "LocalRecorder"}), timeout=15) as r:
        return r.read(64 * 1024).decode("utf-8", "replace")


def _parts(version):
    return tuple(int(x) for x in re.findall(r"\d+", version)[:3])


def _state_file():
    return app_dir() / "update.json"


def _load():
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def check(now=None, current="", fetch=_fetch) -> str:
    """The newer version to tell about, or "". At most one request a week; quiet when offline."""
    now = time.time() if now is None else now
    state = _load()
    if now - state.get("checked", 0) < WEEK:
        return ""
    state["checked"] = now
    try:
        m = re.search(r'^version\s*=\s*"([^"]+)"', fetch(URL), re.M)
    except Exception:
        m = None
    newest = m.group(1) if m else ""
    news = newest and _parts(newest) > _parts(current) and newest != state.get("told")
    if news:
        state["told"] = newest
    try:
        _state_file().write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass
    return newest if news else ""
