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
