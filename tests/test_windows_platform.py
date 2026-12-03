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
