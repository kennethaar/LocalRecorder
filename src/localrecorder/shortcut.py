"""The global shortcut that starts and stops a recording.

On Wayland an app cannot grab keys itself; the desktop must run a command for it. On KDE Plasma
the app registers `localrecorder toggle` with kglobalaccel, the same way System Settings stores
a command shortcut (a desktop file with X-KDE-GlobalAccel-CommandShortcut, component
"<file>.desktop", action "_launch"). Elsewhere it tells the user which command to bind."""
import os
import shlex
import subprocess
import sys
from pathlib import Path

COMPONENT = "localrecorder-toggle.desktop"
MODS = {"ctrl": 0x04000000, "alt": 0x08000000, "shift": 0x02000000, "meta": 0x10000000}


def key_code(text: str) -> int:
    """"Ctrl+Alt+R" as a Qt key code, the form kglobalaccel takes."""
    code = 0
    parts = [p.strip() for p in text.split("+") if p.strip()]
    for p in parts[:-1]:
        code |= MODS[p.lower()]
    key = parts[-1]
    if len(key) == 1:
        code |= ord(key.upper())
    elif key.upper().startswith("F") and key[1:].isdigit():
        code |= 0x01000030 + int(key[1:]) - 1
    else:
        raise ValueError("Unknown key: " + key)
    return code


def available() -> bool:
    """False where the app cannot set up the shortcut, so it is not offered."""
    return sys.platform != "win32"


def toggle_command() -> list[str]:
    launcher = os.environ.get("LOCALRECORDER_LAUNCHER")
    return ([launcher] if launcher else [sys.executable, "-m", "localrecorder"]) + ["toggle"]


def is_kde() -> bool:
    return "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def desktop_file() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "applications" / COMPONENT


def _gdbus(method, *args):
    return subprocess.run(["gdbus", "call", "--session", "--dest", "org.kde.kglobalaccel", "--object-path",
                           "/kglobalaccel", "--method", "org.kde.KGlobalAccel." + method, *args],
                          capture_output=True, text=True, timeout=5)


def register(keys: str) -> tuple[bool, str]:
    """(done, what happened)."""
    if sys.platform == "win32":
        return False, "not built for Windows yet"
    if not is_kde():
        return False, "bind %s to a key in your desktop's shortcut settings" % shlex.join(toggle_command())
    f = desktop_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("[Desktop Entry]\nType=Application\nName=Local Recorder: start or stop recording\n"
                 "Exec=%s\nIcon=media-record\nTerminal=false\nNoDisplay=true\n"
                 "X-KDE-GlobalAccel-CommandShortcut=true\n" % shlex.join(toggle_command()), encoding="utf-8")
    action = "['%s', '_launch', 'Local Recorder', 'Start or stop recording']" % COMPONENT
    try:
        r = _gdbus("doRegister", action)
        if r.returncode:
            return False, r.stderr.strip()
        # 2 = SetPresent, 4 = NoAutoloading: use these keys now, not what was stored before.
        r = _gdbus("setShortcut", action, "[%d]" % key_code(keys), "6")
        if r.returncode:
            return False, r.stderr.strip()
        got = r.stdout.strip()
        if str(key_code(keys)) not in got:
            return False, "the keys are taken by something else (%s)" % got
        return True, "registered with KDE"
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return False, str(e)


def open_settings(keys: str) -> None:
    """Where the user changes the keys: KDE's Shortcuts page, found under Local Recorder."""
    if is_kde():
        subprocess.Popen(["systemsettings", "kcm_keys"], start_new_session=True)
