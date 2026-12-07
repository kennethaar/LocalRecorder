"""Where the app keeps its settings, log and work files, per OS."""
import os
import sys
from pathlib import Path


def app_dir() -> Path:
    """%LOCALAPPDATA%\\LocalRecorder on Windows, $XDG_DATA_HOME/localrecorder elsewhere.
    LOCALRECORDER_HOME overrides both, so tests never touch the user's real data."""
    override = os.environ.get("LOCALRECORDER_HOME")
    if override:
        d = Path(override)
    elif sys.platform == "win32":
        d = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "LocalRecorder"
    else:
        d = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "localrecorder"
    d.mkdir(parents=True, exist_ok=True)
    return d


def default_folder() -> Path:
    """Where recordings go until the user picks another folder."""
    if sys.platform == "win32":
        return Path.home() / "Documents" / "Meeting Recordings"
    try:
        import subprocess
        music = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=2).stdout.strip()
        if music and Path(music) != Path.home():
            return Path(music) / "Meeting Recordings"
    except Exception:
        pass
    return Path.home() / "Meeting Recordings"


def tell_launcher() -> None:
    """The launcher's window (Windows) stays until the app's first window shows, so there is
    no gap between the two: it waits for the file LOCALRECORDER_READY names. Said once."""
    p = os.environ.pop("LOCALRECORDER_READY", "")
    if p:
        try:
            open(p, "w").close()
        except OSError:
            pass


def log_path() -> Path:
    return app_dir() / "localrecorder.log"
