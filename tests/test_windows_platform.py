"""Windows-only behaviour of the transcriber."""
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
