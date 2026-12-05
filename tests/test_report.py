"""Copy for a bug report: the log, with what is private taken out. Lines as the app writes them."""
from localrecorder import log

HOME = r"C:\Users\jdoe"
REC = r"C:\Users\jdoe\Documents\Meeting Recordings"
APP = r"C:\Users\jdoe\OneDrive - Contoso AB\LocalRecorder-main"
LINES = [
    r"2026-12-05 10:00:00.000 [app] Started v0.13.0 (Python 3.12.8, Qt platform windows) from " + APP + r"\src\localrecorder",
    r"2026-12-05 10:01:00.000 [app] Transcript player opened: " + REC + r"\2026-12-03 182600 - Salary talk with Anna - 0A1B2C3D.m4a (210 lines)",
    r"2026-12-05 10:02:00.000 [notes] === Notes for 2026-12-03 182600 - Salary talk with Anna - 0A1B2C3D.srt ===",
    r'2026-12-05 10:03:00.000 [notes] Left out (words not found) todo: ask for a raise [0:12:03] "I want ten percent more"',
    r"2026-12-05 10:03:01.000 [notes] Left out (check said no) waiting: offer from Anna",
    r"2026-12-05 10:04:00.000 [app] Rename to 'Salary talk with Anna' when the transcript is done",
    r"2026-12-05 10:05:00.000 [capture] microphone Jabra Evolve2 65 (jdoe's headset) stopped: AssertionError()",
    r"2026-12-05 10:06:00.000 [notes] Summary engine ready: C:\Users\jdoe\AppData\Local\LocalRecorder\llama\b1\llama-server.exe (3 s)",
    r"2026-12-05 10:07:00.000 [transcribe] Language: en",
]


def _report():
    return log.redact("\n".join(LINES), home=HOME, recordings=REC, app=APP, user="jdoe",
                      devices=["Jabra Evolve2 65 (jdoe's headset)"])


def test_the_report_has_no_names_paths_or_words_from_a_call():
    out = _report()
    for private in ("jdoe", "Anna", "Salary", "raise", "ten percent", "Contoso", "Jabra", "Meeting Recordings"):
        assert private not in out, private


def test_the_report_keeps_what_helps_find_the_bug():
    out = _report().splitlines()
    assert len(out) == len(LINES)                                 # one line for each line
    assert "Started v0.13.0 (Python 3.12.8, Qt platform windows) from <app>" in out[0]
    assert "<recordings>" in out[1] and "2026-12-03 182600 - <title> - 0A1B2C3D.m4a (210 lines)" in out[1]
    assert "Left out (words not found) todo: <text>" in out[3]
    assert "microphone <device 1> stopped: AssertionError()" in out[6]
    assert r"~\AppData\Local\LocalRecorder\llama\b1\llama-server.exe" in out[7]
    assert out[8].endswith("Language: en")


def test_settings_offers_a_copy_for_a_bug_report_beside_the_log(monkeypatch):
    from PySide6.QtWidgets import QPushButton
    from test_screens import _settings
    d = _settings(monkeypatch)
    texts = [b.text() for b in d.findChildren(QPushButton)]
    assert texts.index("Copy for a bug report") == texts.index("Open log file") + 1
    copied = []
    d.copy_report.connect(lambda: copied.append(1))
    [b for b in d.findChildren(QPushButton) if b.text() == "Copy for a bug report"][0].click()
    assert copied == [1]
    d.reject()
