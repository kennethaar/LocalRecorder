"""Windows: who the app is, so its notifications say Local Recorder and show its red dot, not
"Python" (2026-12-05). The process takes an AppUserModelID before any window shows; the ID's
name and icon are registered for the user (HKCU, no admin) and removed by Uninstall."""
import sys
from pathlib import Path

from . import APP_NAME

AUMID = "LocalRecorder"
KEY = r"Software\Classes\AppUserModelId\LocalRecorder"


def claim() -> None:
    """Before the first window or tray icon: Windows reads it when they are made."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)


def register(icon: Path, key: str = KEY) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, str(icon))


def forget(key: str = KEY) -> None:
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except FileNotFoundError:
        pass
