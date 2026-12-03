"""Record only the call app: Others is what Teams (or Zoom, or the browser) plays, not music or
notification sounds from other apps. Where it cannot, the speakers are recorded as before."""
import os
import subprocess
import sys
import time

import numpy as np
import pytest

from localrecorder import callaudio, states


def test_on_windows_every_process_of_the_call_app_is_heard_exactly_once():
    """Windows hears a process and its children, not its grandchildren (measured), so every
    other generation of the app's tree is recorded: each sound is in once, none twice. Teams plays
    from msedgewebview2.exe, two generations below ms-teams.exe."""
    procs = [  # (pid, parent pid, exe)
        (100, 1, "explorer.exe"),
        (200, 100, "ms-teams.exe"), (210, 200, "msedgewebview2.exe"), (211, 210, "msedgewebview2.exe"),
        (212, 210, "msedgewebview2.exe"), (213, 211, "msedgewebview2.exe"), (220, 200, "ms-teams.exe"),
        (300, 100, "spotify.exe"),
        (400, 100, "chrome.exe"), (410, 400, "chrome.exe"),
    ]
    assert callaudio.windows_targets(procs, "Teams") == [200, 211, 212]
    assert callaudio.windows_targets(procs, "Chrome") == [400]
    assert callaudio.windows_targets(procs, "Zoom") == []


def test_on_linux_the_call_apps_streams_are_recorded():
    streams = [
        {"index": 7, "properties": {"application.process.binary": "teams-for-linux", "application.name": "Teams"}},
        {"index": 8, "properties": {"application.process.binary": "spotify", "application.name": "Spotify"}},
        {"index": 9, "properties": {"application.process.binary": "teams-for-linux"}},
    ]
    assert callaudio.linux_streams(streams, "Teams") == [7, 9]
    assert callaudio.linux_streams(streams, "Zoom") == []


def test_the_panel_says_when_only_the_call_app_is_recorded():
    assert states.others_line("Teams") == "Teams only"
    assert states.others_line("") == "your speakers"


@pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("LOCALRECORDER_LIVE"),
                    reason="Windows, with LOCALRECORDER_LIVE=1: plays the inaudible tone")
def test_live_windows_records_one_process_and_not_another():
    """Two processes play the inaudible tone for one second each, one after the other. Each
    recording holds about one second of tone: its own, not the other's."""
    def player(delay):
        code = ("import sys, time; sys.path.insert(0, %r); import soundcard as sc; from quiet_tone import inaudible_tone; "
                "time.sleep(%s); sc.default_speaker().play(inaudible_tone(1.0), samplerate=48000); time.sleep(0.5)"
                % (os.path.dirname(__file__), delay))
        return subprocess.Popen([sys.executable, "-c", code])
    procs = {"first": player(1.0), "second": player(2.5)}
    got = {name: [] for name in procs}
    try:
        recs = {name: callaudio.ProcessLoopback(p.pid, name).recorder(48000, 2, 480).__enter__() for name, p in procs.items()}
        end = time.monotonic() + 20      # until both have played and exited
        while time.monotonic() < end and any(p.poll() is None for p in procs.values()):
            for name, r in recs.items():
                got[name].append(r.record(480))
        for r in recs.values():
            r.__exit__(None, None, None)
    finally:
        for p in procs.values():
            p.wait(10)
    for name in procs:
        audio = np.concatenate(got[name])
        loud = int(np.count_nonzero(np.abs(audio[:, 0]) > 0.02))
        assert 0.3 * 48000 < loud < 1.3 * 48000, "%s: %.2f s of tone, expected about 1" % (name, loud / 48000)
