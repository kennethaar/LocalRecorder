"""Windows-only behaviour of the transcriber."""
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def test_transcriber_runs_below_normal_priority():
    """A new recording may start while transcribing: the transcriber must give way."""
    code = (
        "import ctypes, ctypes.wintypes as w\n"
        "from localrecorder.transcribe import lower_priority\n"
        "lower_priority()\n"
        "k = ctypes.WinDLL('kernel32')\n"
        "k.GetCurrentProcess.restype = w.HANDLE\n"
        "k.GetPriorityClass.argtypes = (w.HANDLE,)\n"
        "print(hex(k.GetPriorityClass(k.GetCurrentProcess())))\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "0x4000"   # BELOW_NORMAL_PRIORITY_CLASS


def test_a_shortcut_becomes_windows_keys():
    from localrecorder import winkeys
    assert winkeys.parse("Ctrl+Alt+R") == (0x0002 | 0x0001 | 0x4000, ord("R"))
    assert winkeys.parse("Ctrl+Shift+F5") == (0x0002 | 0x0004 | 0x4000, 0x74)


def test_a_key_another_app_holds_is_said_to_be_taken():
    from localrecorder import winkeys
    first, second = winkeys.Hotkeys(lambda what: None), winkeys.Hotkeys(lambda what: None)
    try:
        assert first.start({"toggle": "Ctrl+Shift+F24"}) == {"toggle": "ready"}
        assert second.start({"toggle": "Ctrl+Shift+F24"})["toggle"].startswith("taken")
    finally:
        first.stop()
        second.stop()


@pytest.mark.skipif(not __import__("os").environ.get("LOCALRECORDER_LIVE"), reason="presses keys on the real desktop")
def test_pressing_the_keys_reaches_the_app():
    import ctypes
    import time
    from localrecorder import winkeys
    got = []
    h = winkeys.Hotkeys(got.append)
    try:
        assert h.start({"mark": "Ctrl+Shift+F24"}) == {"mark": "ready"}
        u = ctypes.windll.user32
        for vk, up in ((0x11, 0), (0x10, 0), (0x87, 0), (0x87, 2), (0x10, 2), (0x11, 2)):   # Ctrl, Shift, F24
            u.keybd_event(vk, 0, up, 0)
        for _ in range(50):
            if got:
                break
            time.sleep(0.02)
        assert got == ["mark"]
    finally:
        h.stop()


@pytest.mark.skipif(not __import__("os").environ.get("LOCALRECORDER_LIVE"), reason="opens the real microphones")
def test_every_connected_microphone_records():
    """A webcam's microphone (Live! Cam Sync) shares plain float, not the extensible format
    SoundCard asserted on: "The microphone did not start" (2026-12-05). In a process of its own,
    as the capture helper is: SoundCard cannot load where COM was started already."""
    script = """
from localrecorder import capture, devices, wav
sc = devices._sc()
for m in sc.all_microphones(include_loopback=False):
    try:
        with m.recorder(samplerate=wav.RATE, channels=2, blocksize=capture.BLOCK) as r:
            assert r.record(numframes=capture.BLOCK).shape[1] == 2
    except Exception as e:
        print("FAILED %s: %r" % (m.name, e))
"""
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and "FAILED" not in out.stdout, out.stdout + out.stderr


def test_notifications_come_from_local_recorder_not_python():
    """Windows named the app's notifications "Python" (2026-12-05)."""
    script = """
import ctypes
from localrecorder import appid
appid.claim()
p = ctypes.c_wchar_p()
ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(p))
print(p.value)
"""
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "LocalRecorder", out.stdout + out.stderr


def test_windows_knows_the_name_and_icon_and_uninstall_forgets_them(tmp_path):
    import winreg
    from localrecorder import appid
    key = r"Software\LocalRecorderTest\AppUserModelId\LocalRecorder"
    icon = tmp_path / "icon.png"
    icon.write_bytes(b"png")
    try:
        appid.register(icon, key=key)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            assert winreg.QueryValueEx(k, "DisplayName")[0] == "Local Recorder"
            assert winreg.QueryValueEx(k, "IconUri")[0] == str(icon)
        appid.forget(key=key)
        with pytest.raises(FileNotFoundError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, key)
        appid.forget(key=key)   # forgetting twice is fine
    finally:
        for k in (key, r"Software\LocalRecorderTest\AppUserModelId", r"Software\LocalRecorderTest"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)
            except OSError:
                pass


def test_a_notification_names_the_app_once():
    """Windows shows Local Recorder above it; a title saying it again was cut (Krug)."""
    from localrecorder import app
    assert app.NOTE_TITLE == ""


def test_a_helper_is_one_process_started_by_the_app():
    """The env's pythonw.exe is a redirector that starts Python as a second process, which cost up
    to 10 s on a scanned PC (0.18.0: the recorder ready 14 s after the start): helpers start the
    env's Python directly, still in the env."""
    import os
    import time
    from localrecorder import child
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    c = child.Child()
    got, ended = [], []
    c.line.connect(got.append)
    c.finished.connect(lambda code, err: ended.append(err))
    c.start([child.interpreter(), "-c", "import os, sys; print(os.getppid()); print(sys.prefix)"])
    end = time.monotonic() + 20
    while not ended and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert got == [str(os.getpid()), sys.prefix], ended


def _shown_on_the_desktop(code):
    """Runs code with the real Windows desktop (not offscreen); it prints a JSON result."""
    import json
    import os
    env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)
    assert out.returncode == 0, out.stderr[-3000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


_FRAMES = """
import ctypes, ctypes.wintypes as w, json, time
from PySide6.QtWidgets import QApplication
q = QApplication([])
def frame(win):
    h, r = int(win.winId()), w.RECT()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r))   # what is seen
    class MI(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("rc", w.RECT), ("work", w.RECT), ("f", w.DWORD)]
    mi = MI(); mi.cb = ctypes.sizeof(MI)
    ctypes.windll.user32.GetMonitorInfoW(ctypes.windll.user32.MonitorFromWindow(h, 2), ctypes.byref(mi))
    a = mi.work
    return [r.left - a.left, r.top - a.top, a.right - r.right, a.bottom - r.bottom]   # each >= 0: all of it shows
def settle(s=0.6):
    end = time.monotonic() + s
    while time.monotonic() < end:
        q.processEvents(); time.sleep(0.01)
"""


def test_the_recording_window_shows_whole_title_bar_included():
    out = _shown_on_the_desktop(_FRAMES + """
from localrecorder.windows import Notice
from localrecorder import states
n = Notice()
v = states.notice_view("Saved", "busy")
n.show_view(v.heading, "Weekly meeting with a long name", "Sat 6 Dec, 10:15", True, v.primary, "Writing it down: 40%", 40)
n.show_near_tray()
settle()
print(json.dumps(frame(n)))
""")
    assert min(out) >= 0, out


def test_a_transcript_window_shows_whole_wherever_windows_put_it():
    out = _shown_on_the_desktop(_FRAMES + """
from PySide6.QtGui import QGuiApplication
from localrecorder import transcript
from localrecorder.windows import TranscriptWindow
class P:
    duration, position, playing, error, path = 10.0, 0.0, False, "", "x.wav"
    def pause(self): pass
    def play(self, s=None): pass
    def seek(self, s): pass
none = lambda: None
win = TranscriptWindow("Weekly", transcript.parse_rows(["0.5\t2.0\tMe\tHello"]), P(), lambda: True, none, none, none, none)
a = QGuiApplication.primaryScreen().availableGeometry()
win.move(a.right() - 300, a.bottom() - 200)   # where a cascade or a last position could put it
win.show()
settle()
print(json.dumps(frame(win)))
""")
    assert min(out) >= 0, out


def test_start_with_windows_runs_the_launcher_and_can_be_turned_off():
    import winreg
    from localrecorder import detect
    key = r"Software\LocalRecorderTest\Run"
    try:
        assert detect.autostart_supported()
        detect.set_autostart(True, key=key)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            command = winreg.QueryValueEx(k, "LocalRecorder")[0]
        launcher = str(detect.windows_launcher())
        assert launcher.endswith("localrecorder.cmd") and ('"%s"' % launcher) in command
        assert detect.autostart_on(key=key)
        detect.set_autostart(False, key=key)
        assert not detect.autostart_on(key=key)
        detect.set_autostart(False, key=key)   # off twice is fine
    finally:
        for k in (key, r"Software\LocalRecorderTest"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)
            except OSError:
                pass


_STUB_APP = """
import ctypes, json, os, pathlib, sys
b = ctypes.create_unicode_buffer(1024)
ctypes.windll.kernel32.GetModuleFileNameW(None, b, 1024)
home = pathlib.Path(os.environ["LOCALRECORDER_HOME"])
(home / "started.json").write_text(json.dumps({"program": b.value, "env": sys.prefix}))
pathlib.Path(os.environ["LOCALRECORDER_READY"]).touch()
"""


def _launch(data):
    """Starts the app with localrecorder.cmd, as the user does, in a data folder whose env is
    already synced; its app only says which program file it runs from and in which env."""
    import json
    import shutil
    from pathlib import Path
    repo = Path(__file__).resolve().parents[1]
    env = data / "env"
    if not env.exists():
        dev = Path(sys.prefix)
        (env / "Scripts").mkdir(parents=True)
        shutil.copy(dev / "pyvenv.cfg", env)
        shutil.copy(dev / "Scripts" / "pythonw.exe", env / "Scripts")
        (env / "synced").mkdir()
        for f in ("uv.lock", "pyproject.toml"):
            shutil.copy(repo / f, env / "synced")
        app = env / "Lib" / "site-packages" / "localrecorder"
        app.mkdir(parents=True)
        (app / "__init__.py").write_text("")
        (app / "__main__.py").write_text(_STUB_APP)
    (data / "started.json").unlink(missing_ok=True)
    run_env = dict(os.environ, LOCALRECORDER_HOME=str(data))
    subprocess.run(["cmd", "/d", "/c", str(repo / "localrecorder.cmd")], env=run_env, capture_output=True, timeout=60)
    return json.loads((data / "started.json").read_text())


def test_the_app_starts_from_one_program_file_windows_can_remember(tmp_path):
    """Windows remembers per program file whether a tray icon shows or hides under ^. The app ran
    from uv's Python, a new file to Windows after each Python update, and the dot was nowhere to
    be seen (2026-12-07). It runs from LocalRecorder.exe in the app's folder, in its env."""
    for _ in range(2):
        got = _launch(tmp_path)
        assert os.path.normcase(got["program"]) == os.path.normcase(str(tmp_path / "program" / "LocalRecorder.exe"))
        assert os.path.normcase(got["env"]) == os.path.normcase(str(tmp_path / "env"))


def test_after_a_python_update_the_app_starts_from_the_same_file(tmp_path):
    import time
    _launch(tmp_path)
    end = time.monotonic() + 20   # the app from the first start may still be exiting
    for f in ("LocalRecorder.exe", "python312.dll"):
        while True:
            try:
                (tmp_path / "program" / f).write_bytes(b"the Python before the update")
                break
            except PermissionError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.2)
    got = _launch(tmp_path)
    assert os.path.normcase(got["program"]) == os.path.normcase(str(tmp_path / "program" / "LocalRecorder.exe"))


def test_helpers_of_the_app_started_from_its_program_file_are_one_process(tmp_path):
    """The program file has no Python beside it: a helper must not fall back to the env's
    redirector, which starts Python as a second process (0.18.1)."""
    _launch(tmp_path)
    out = subprocess.run([str(tmp_path / "program" / "LocalRecorder.exe"), "-c",
                          "import sys; from localrecorder import child; print(child.interpreter()); print(sys.base_prefix)"],
                         env=dict(os.environ, __PYVENV_LAUNCHER__=str(sys.prefix) + r"\Scripts\pythonw.exe"),
                         capture_output=True, text=True, timeout=60)
    interpreter, base = out.stdout.split("\n")[:2]
    assert os.path.normcase(interpreter) == os.path.normcase(os.path.join(base, "pythonw.exe")), out.stderr
