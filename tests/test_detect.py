"""Call detection: a call is an app using both the microphone and the speakers (Linux), or a call
app using the microphone (Windows). Dictation, which uses only the microphone, never counts."""
import sys

from localrecorder import detect, states

C920 = {"index": 3020, "name": "alsa_input.usb-C920.analog-stereo", "properties": {"device.class": "sound"}}
MONITOR = {"index": 3021, "name": "alsa_output.pci.analog-stereo.monitor", "properties": {"device.class": "monitor"}}
SOURCES = [C920, MONITOR]


def stream(source_or_sink, binary, name, pid, key):
    return {key: source_or_sink, "properties": {
        "application.process.binary": binary, "application.name": name, "application.process.id": str(pid)}}


def mic(binary, name="x", pid=100, source=3020):
    return stream(source, binary, name, pid, "source")


def out(binary, name="x", pid=100):
    return stream(1, binary, name, pid, "sink")


def test_a_browser_using_mic_and_speakers_is_a_call():
    assert detect.linux_call([mic("chrome", "Google Chrome", 200)], [out("chrome", "Google Chrome", 201)], SOURCES) == "Chrome"
    assert detect.linux_call([mic("teams-for-linux")], [out("teams-for-linux")], SOURCES) == "Teams"
    assert detect.linux_call([mic("zoom")], [out("zoom")], SOURCES) == "Zoom"


def test_an_app_this_list_does_not_know_goes_by_its_own_name():
    assert detect.linux_call([mic("jitsi-meet", "Jitsi Meet")], [out("jitsi-meet", "Jitsi Meet")], SOURCES) == "Jitsi Meet"


def test_dictation_uses_only_the_microphone_so_it_is_no_call():
    assert detect.linux_call([mic("handy", "Handy")], [out("firefox", "Firefox")], SOURCES) == ""
    assert detect.linux_call([], [out("chrome")], SOURCES) == ""


def test_recording_the_speakers_is_not_using_the_microphone():
    """A screen recorder records the speakers' monitor and may play too: not a call."""
    assert detect.linux_call([mic("obs", source=3021)], [out("obs")], SOURCES) == ""


def test_this_app_never_counts_itself():
    assert detect.linux_call([mic("python3.12", pid=500)], [out("python3.12", pid=500)], SOURCES, exclude={500}) == ""


def test_windows_call_apps_using_the_microphone_now():
    def key(name, start=133, stop=0):
        return (name, start, stop)
    assert detect.windows_call([key("MSTeams_8wekyb3d8bbwe")]) == "Teams"
    assert detect.windows_call([key("C:#Users#a#AppData#Local#Microsoft#Teams#current#Teams.exe")]) == "Teams"
    assert detect.windows_call([key("C:#Program Files#Google#Chrome#Application#chrome.exe")]) == "Chrome"
    assert detect.windows_call([key("C:#Users#a#AppData#Roaming#Zoom#bin#Zoom.exe")]) == "Zoom"
    assert detect.windows_call([key("C:#Program Files#Handy#handy.exe")]) == ""          # not a call app
    assert detect.windows_call([key("MSTeams_8wekyb3d8bbwe", stop=134)]) == ""          # finished
    assert detect.windows_call([key("MSTeams_8wekyb3d8bbwe", start=0)]) == ""           # never used


def test_a_call_must_be_seen_twice_to_start_and_gone_twice_to_end():
    """A browser checking the microphone for a moment, or a call reconnecting, changes nothing."""
    w = detect.CallWatch()
    assert w.feed("Chrome") is None
    assert w.feed("") is None                    # a blip
    assert w.feed("Chrome") is None
    assert w.feed("Chrome") == ("started", "Chrome")
    assert w.feed("") is None                    # reconnecting
    assert w.feed("Chrome") is None
    assert w.feed("") is None
    assert w.feed("") == ("ended", "Chrome")
    assert w.active == ""


def test_panel_words_for_a_call():
    """The status line takes the meters' place; Discard takes Bookmark's."""
    v = states.recording_lines("00:00:04", "Started", app="Chrome")
    assert (v.hint, v.primary, v.second, v.bookmark) == ("Started for the call in Chrome", "Stop", "Discard", False)
    v = states.recording_lines("00:42:10", "Ending", ends_in=58)
    assert (v.hint, v.primary, v.second, v.bookmark) == ("The call ended. Stops in 0:58", "Stop now", "Keep going", False)
    v = states.recording_lines("00:42:10", "Ended")
    assert (v.hint, v.primary, v.second) == ("The call ended. Stop to save.", "Stop", "")
    v = states.recording_lines("01:00:00", "Again")
    assert v.hint == "Started again: the last part stopped early"


def test_start_with_the_computer_on_linux(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("LOCALRECORDER_LAUNCHER", "/opt/lr/localrecorder")
    detect.set_autostart(True)
    f = tmp_path / "autostart" / "localrecorder.desktop"
    assert "Exec=/opt/lr/localrecorder\n" in f.read_text() and detect.autostart_on()
    detect.set_autostart(False)
    assert not f.exists() and not detect.autostart_on()


def test_discard_moves_to_the_trash_not_away(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()      # as ~/.local/share always is
    wav = tmp_path / "2026-12-02 093000 - Call in Chrome - ABCDEF12.wav"
    wav.write_bytes(b"audio")
    assert detect.discard(wav)
    assert not wav.exists()
    if sys.platform.startswith("linux"):   # Windows: the Recycle Bin, which a test cannot look in
        assert any(p.read_bytes() == b"audio" for p in (tmp_path / "data").rglob("*.wav"))
