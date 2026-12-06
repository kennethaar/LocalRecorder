import time

from localrecorder.paths import log_path


def test_the_wait_from_they_agreed_to_recording_is_logged(monkeypatch):
    """Starting... shows until the capture helper says it records: the log says how long."""
    import json
    from types import SimpleNamespace
    from localrecorder.app import App
    msg = (json.dumps({"state": "Recording", "detail": "Mic / Speakers", "others": ""}) + "\n").encode()
    lines = [msg]
    cap = SimpleNamespace(canReadLine=lambda: bool(lines), readLine=lambda: lines.pop())
    f = SimpleNamespace(cap=cap, state="Starting", s=SimpleNamespace(only_me=True), session_start=0.0,
                        started_at=time.monotonic() - 1.5, show_state=lambda: None, start_live=lambda: None)
    App.capture_line.__get__(f)(msg)
    assert f.state == "Recording"
    assert "Recording 1.5 s after Start" in log_path().read_text(encoding="utf-8")
