"""Is a call on? Checked every 2 s by the app.

Linux: PipeWire (through its pulse server, `pactl -f json`) lists every app recording or playing.
A call is one app using the microphone and the speakers at the same time. Dictation (Handy) uses
only the microphone, and a screen recorder records the speakers' monitor, not a microphone, so
neither counts. A browser call could be Teams, Meet or Jitsi; only the browser shows.

Windows: Windows lists the apps using the microphone now (CapabilityAccessManager ConsentStore:
LastUsedTimeStop = 0). It does not say who plays, so a call is a known call app using the
microphone. This is the Windows MeetingRecorder's Teams check, widened to other call apps.

Also here: Start with the computer."""
import functools
import json
import os
import re
import subprocess
import sys
from pathlib import Path

NAMES = {   # program name -> what the panel calls it
    "chrome": "Chrome", "google-chrome": "Chrome", "chromium": "Chromium", "chromium-browser": "Chromium",
    "firefox": "Firefox", "firefox-bin": "Firefox", "msedge": "Edge", "microsoft-edge": "Edge",
    "brave": "Brave", "vivaldi-bin": "Vivaldi", "opera": "Opera",
    "teams-for-linux": "Teams", "teams": "Teams", "ms-teams": "Teams", "msteams": "Teams",
    "zoom": "Zoom", "slack": "Slack", "discord": "Discord", "signal-desktop": "Signal",
    "skypeforlinux": "Skype", "webex": "Webex",
}
WINDOWS_APPS = ("teams", "ms-teams", "msteams", "zoom", "slack", "chrome", "msedge", "firefox", "brave",
                "discord", "signal", "webex", "ciscowebexstart", "skype")


def _name(props):
    binary = (props.get("application.process.binary") or "").lower()
    return NAMES.get(binary) or props.get("application.name") or binary or "an app"


def linux_call(source_outputs, sink_inputs, sources, exclude=frozenset()) -> str:
    """The app in a call, or "". Inputs are pactl's JSON lists."""
    monitors = {s["index"] for s in sources
                if s.get("properties", {}).get("device.class") == "monitor" or str(s.get("name", "")).endswith(".monitor")}

    def who(streams, key, skip_monitors):
        found = {}
        for s in streams:
            p = s.get("properties", {})
            try:
                if int(p.get("application.process.id", -1)) in exclude:
                    continue
            except ValueError:
                pass
            if skip_monitors and s.get(key) in monitors:
                continue
            ident = (p.get("application.process.binary") or p.get("application.name") or "").lower()
            if ident:
                found[ident] = p
        return found

    talking = who(source_outputs, "source", True)
    playing = who(sink_inputs, "sink", False)
    for ident, props in talking.items():
        if ident in playing:
            return _name(props)
    return ""


def windows_call(entries) -> str:
    """entries: (ConsentStore key name, LastUsedTimeStart, LastUsedTimeStop). The call app
    using the microphone now, or ""."""
    for key, start, stop in entries:
        if not (start and start > 0 and stop == 0):
            continue
        if key.lower().startswith("msteams_"):
            return "Teams"
        exe = re.sub(r"\.exe$", "", key.rsplit("#", 1)[-1].lower())
        if exe in WINDOWS_APPS:
            return NAMES.get(exe) or exe.capitalize()
    return ""


class CallWatch:
    """Turns the 2-second checks into events. Seen twice in a row starts a call; gone twice in a
    row ends it. A browser trying the microphone for a moment, or a call reconnecting, is not
    an event."""

    def __init__(self):
        self.active = ""
        self._last = ""

    def feed(self, app):
        before, self._last = self._last, app
        if not self.active and app and app == before:
            self.active = app
            return ("started", app)
        if self.active and not app and not before:
            ended, self.active = self.active, ""
            return ("ended", ended)
        return None


# ------------------------------------------------------------------ reading the system
@functools.cache   # asked every 2 s; pactl does not come or go while the app runs
def available() -> bool:
    """Whether calls can be seen here: offer the setting only where it works."""
    if sys.platform == "win32":
        return True
    import shutil   # here: it loads bz2 and lzma, a slow start on Windows
    return shutil.which("pactl") is not None


def _pactl(what):
    r = subprocess.run(["pactl", "-f", "json", "list", what], capture_output=True, text=True, timeout=1.5)
    return json.loads(r.stdout or "[]") if r.returncode == 0 else []


def _windows_entries():
    import winreg
    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    out = []

    def read(path, name):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                start = winreg.QueryValueEx(k, "LastUsedTimeStart")[0]
                stop = winreg.QueryValueEx(k, "LastUsedTimeStop")[0]
            out.append((name, start, stop))
        except OSError:
            pass

    for sub in (base, base + r"\NonPackaged"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                i = 0
                while True:
                    try:
                        name = winreg.EnumKey(k, i)
                    except OSError:
                        break
                    if name != "NonPackaged":
                        read(sub + "\\" + name, name)
                    i += 1
        except OSError:
            pass
    return out


def current_call(exclude=frozenset()) -> str:
    """The app in a call now, or "". Never raises: a failed check is "no call"."""
    try:
        if sys.platform == "win32":
            return windows_call(_windows_entries())
        return linux_call(_pactl("source-outputs"), _pactl("sink-inputs"), _pactl("sources"), exclude)
    except Exception:
        return ""


# ------------------------------------------------------------------ start with the computer
def _autostart_file() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "autostart" / "localrecorder.desktop"


def _launcher() -> str:
    import shlex
    launcher = os.environ.get("LOCALRECORDER_LAUNCHER")
    return shlex.quote(launcher) if launcher else shlex.join([sys.executable, "-m", "localrecorder"])


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "LocalRecorder"


def windows_launcher() -> Path:
    """localrecorder.cmd at the top of the app's folder: it brings the libraries up to date first."""
    return Path(__file__).resolve().parents[2] / "localrecorder.cmd"


def autostart_supported() -> bool:
    return True


def autostart_on(key: str = RUN_KEY) -> bool:
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                winreg.QueryValueEx(k, RUN_NAME)
            return True
        except OSError:
            return False
    return _autostart_file().exists()


def set_autostart(on: bool, key: str = RUN_KEY) -> None:
    """Windows: the user's Run key (no admin) starts the launcher, minimized, at sign-in."""
    if sys.platform == "win32":
        import winreg
        if on:
            cmd = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ,
                                  '"%s" /d /c start "" /min "%s"' % (cmd, windows_launcher()))
        else:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, RUN_NAME)
            except OSError:
                pass
        return
    f = _autostart_file()
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("[Desktop Entry]\nType=Application\nName=Local Recorder\nComment=Records your calls\n"
                     "Exec=%s\nIcon=media-record\nTerminal=false\nX-GNOME-Autostart-enabled=true\n" % _launcher(),
                     encoding="utf-8")
    elif f.exists():
        f.unlink()
