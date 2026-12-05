"""The global shortcut that starts and stops a recording.

On Wayland an app cannot grab keys itself; the desktop must run a command for it. On KDE Plasma
the app registers `localrecorder toggle` with kglobalaccel, the same way System Settings stores
a command shortcut (a desktop file with X-KDE-GlobalAccel-CommandShortcut, component
"<file>.desktop", action "_launch"). Elsewhere it tells the user which command to bind.
Ctrl+Alt+M (`localrecorder mark`) marks a moment while recording, registered the same way."""
import os
import shlex
import subprocess
import sys
from pathlib import Path

COMPONENT = "localrecorder-toggle.desktop"
MARK_COMPONENT = "localrecorder-mark.desktop"
MARK_KEYS = "Ctrl+Alt+M"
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
    """False where the app cannot set up the shortcut, so it is not offered. Windows: winkeys.py,
    set up each time the app starts. Linux: registered with KDE, or a command to bind."""
    return True


def changeable() -> bool:
    """Settings offers Change... only where it opens somewhere to change the keys: KDE's page."""
    return sys.platform != "win32" and is_kde()


def toggle_command(what="toggle") -> list[str]:
    launcher = os.environ.get("LOCALRECORDER_LAUNCHER")
    return ([launcher] if launcher else [sys.executable, "-m", "localrecorder"]) + [what]


def is_kde() -> bool:
    return "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def desktop_file(component=COMPONENT) -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "applications" / component


def _gdbus(method, *args):
    return subprocess.run(["gdbus", "call", "--session", "--dest", "org.kde.kglobalaccel", "--object-path",
                           "/kglobalaccel", "--method", "org.kde.KGlobalAccel." + method, *args],
                          capture_output=True, text=True, timeout=5)


def register(keys: str) -> tuple[bool, str]:
    """(done, what happened)."""
    return _register(COMPONENT, "Start or stop recording", "toggle", keys)


def register_mark() -> tuple[bool, str]:
    """Ctrl+Alt+M marks a moment. Set up once: a key the user changed later is left alone."""
    if desktop_file(MARK_COMPONENT).exists():
        return True, "already set up"
    return _register(MARK_COMPONENT, "Mark this moment", "mark", MARK_KEYS)


def _register(component, name, what, keys) -> tuple[bool, str]:
    if sys.platform == "win32":
        return False, "not built for Windows yet"
    if not is_kde():
        return False, "bind %s to a key in your desktop's shortcut settings" % shlex.join(toggle_command(what))
    f = desktop_file(component)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("[Desktop Entry]\nType=Application\nName=Local Recorder: %s\n"
                 "Exec=%s\nIcon=media-record\nTerminal=false\nNoDisplay=true\n"
                 "X-KDE-GlobalAccel-CommandShortcut=true\n" % (name.lower(), shlex.join(toggle_command(what))), encoding="utf-8")
    action = "['%s', '_launch', 'Local Recorder', '%s']" % (component, name)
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


def unregister_all() -> None:
    """Uninstall: KDE forgets both shortcuts. Elsewhere there is nothing to forget."""
    if sys.platform == "win32" or not is_kde():
        return
    for component in (COMPONENT, MARK_COMPONENT):
        try:
            _gdbus("unregister", "'%s'" % component, "'_launch'")
        except (OSError, subprocess.SubprocessError):
            pass


def open_settings(keys: str) -> None:
    """Where the user changes the keys: KDE's Shortcuts page, found under Local Recorder."""
    if is_kde():
        subprocess.Popen(["systemsettings", "kcm_keys"], start_new_session=True)
