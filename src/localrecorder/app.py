"""The app: tray icon, panel and recording window, driving the capture helper and the transcriber
as child processes that talk JSON lines over their stdout.

This process only draws and reacts (DESIGN.md section 25): it never loads numpy, PyAV,
SoundCard, onnxruntime or OpenSSL (the engine does, engine.py), and it never waits for a
helper to start (child.py)."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QLocale, QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox, QSystemTrayIcon

from . import APP_NAME, VERSION, announce, child, detect, engine, instance, live, log, marks, naming, shortcut, states, transcript, update, wav
from .paths import app_dir, log_path, tell_launcher
from .background import Latest
from .settings import Settings
from .txqueue import Queue
from .watchdog import Watchdog
from .transcribe import thread_count
from .windows import TITLE, Hidden, Notice, Panel, RecordingsWindow, SettingsDialog, TranscriptWindow, Welcome, to_front


# Windows names the app above each notification (appid.py): a title saying it again is cut.
NOTE_TITLE = "" if sys.platform == "win32" else APP_NAME
CRASH_RETRIES = 2   # 8 pieces at once, then 4, then 1 (transcribe.BATCH_SIZES)


def say(text):
    log.write(text, "app")


def system_language():
    """The computer's language as Whisper names it ("sv"), for the note before any call is heard."""
    lang = QLocale.system().name().split("_")[0]
    return "no" if lang == "nb" else lang


class App(QObject):
    key_pressed = Signal(str)    # Windows: Ctrl+Alt+R or Ctrl+Alt+M, from winkeys' thread

    def __init__(self, qapp):
        super().__init__()
        self.qapp = qapp
        child.start_launcher()        # before anything loads: see child.py
        self.engine = engine.client()   # loads the heavy libraries in its own process, at once
        first = not Settings.exists()
        self.s = Settings.load()
        self.state = "Ready"
        self.phase = ""
        # Calls: what the check sees, the app in the call, whether this recording started for it,
        # when it stops by itself after the call ended, and the next part's phase.
        self.call = detect.CallWatch()
        self.call_app = ""
        self.for_call = False
        # Asking first (C, 2026-12-08): one click, They agreed: Record; the call's app.
        self.ask_app = ""
        self.ends_at = 0.0
        self.next_phase = ""
        self.rec_path = None        # the .partial.wav being made
        self.pending_title = ""     # a name given with Rename while recording
        self.session_start = 0.0    # when the session's first part started
        self.stop_at = states.LIMIT_MIN
        self.warned = False
        self.continuing = False
        self.for_call_kept = False
        self.closing = False
        self.cap = None
        self.spare, self.spare_opened = None, None   # the capture helper, loaded ahead; what it opened
        self.cap_final = False
        self.started_at = 0.0   # when start() said go: the log times Starting...
        self.levels = (0, 0)
        self.live = None            # writes down the recording while it runs (live.py)
        # Transcribing
        self.tx = None
        self.tx_wav = ""
        self.tx_state = ""          # "", Working, Error
        self.tx_step = self.tx_percent = 0
        self.tx_download = ""
        self.tx_started = 0.0
        self.tx_error = ""
        self.tx_done = False
        self.tx_crashes = {}        # recording -> times the transcriber died on it, started again
        self.tx_rename = ""         # a name given with Rename while transcribing; applied when it ends
        self.tx_language = ""       # what the transcriber heard: the note's language is suggested from it
        self.tx_tsv = app_dir() / "transcribe.tsv"
        self.kept = {}              # Keep the AI loaded: "tx", "ai" -> the helper waiting, loaded
        # Notes (summary, to-dos...): after each transcript, one at a time, in a child process.
        self.nt = None
        self.nt_wav = ""
        self.nt_waiting = []
        self.mine_wav, self.mine_box = "", None   # Your notes: while its box is open, that summary waits
        self.nt_part = self.nt_parts = 0
        self.nt_download = ""
        self.nt_error = ""
        self.nt_done = False
        self.nt_failed = {}         # wav -> why its summary could not be written
        self.nt_out = app_dir() / "notes.json"
        self.an = None              # Write it with local AI, from Settings: the note in one language
        self.hl = None              # the local AI naming a recording's new highlights
        self.hl_wav = ""
        self.hl_waiting = []
        self.an_lang = ""
        self.settings_dialog = None
        self.shrinking = None       # the helper turning a transcribed WAV into an M4A
        self.shrink_wav = ""
        self.shrink_failed = set()  # tried again only at the next start
        self.queue = Queue(app_dir() / "queue.json")
        self.notice_wav = ""
        self.players = {}           # wav -> its open transcript window

        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.build_menu)
        # GNOME has no tray without the AppIndicator extension: the menu goes on the panel.
        self.has_tray = QSystemTrayIcon.isSystemTrayAvailable() and not os.environ.get("LOCALRECORDER_NO_TRAY")
        if not self.has_tray:
            say("No tray on this desktop: the menu is on the panel")
        self.panel = Panel(menu=self.menu, in_taskbar=not self.has_tray)
        self.panel.action.connect(self.toggle)
        self.panel.other.connect(self.second_button)
        self.panel.cancel.connect(self.cancel_ask)
        self.panel.copy.connect(self.tell_others)
        self.panel.mark.connect(self.mark)
        self.marks, self.part_start = [], 0.0   # this part's marks, in seconds from its start
        self.panel.can_close = lambda: self.state not in ("Recording", "Starting", "Saving")   # Asking: closing says no
        self.hidden = Hidden()
        self.panel.closed.connect(self.panel_hidden)
        self.notice = Notice()
        self.notice.primary.connect(self.notice_primary)
        self.notice.rename.connect(lambda: self.rename(self.notice_wav))
        self.notice.mine.connect(self.edit_mine)
        self.notice.closed.connect(self.tell_tray)

        self.icons = {k: tray_icon(k) for k in ("idle", "recording")}
        self.tray = QSystemTrayIcon(self.icons["idle"])
        self.tray.setToolTip(APP_NAME)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_click)
        self.tray.messageClicked.connect(self.message_clicked)
        self.update_news = ""
        self.click_wav = ""   # the recording a click on the last message opens
        self.engine.update_found.connect(self.tell_update)
        if self.has_tray:
            self.tray.show()

        self.server = QLocalServer(self)
        instance.listen(self.server, self.command)
        self.hotkeys, self.keys_got = None, {}
        if sys.platform == "win32":   # set up at each start: Windows keeps nothing of them
            from . import winkeys
            self.key_pressed.connect(self.command)
            self.hotkeys = winkeys.Hotkeys(self.key_pressed.emit)
            got = self.keys_got = self.hotkeys.start({"toggle": self.s.shortcut, "mark": shortcut.MARK_KEYS})
            say("Shortcuts: %s %s, %s %s" % (self.s.shortcut, got.get("toggle"), shortcut.MARK_KEYS, got.get("mark")))

        say("Started v%s (Python %s, Qt platform %s) from %s" % (VERSION, sys.version.split()[0], QGuiApplication.platformName(), Path(__file__).parent))
        self.recover()
        self.watchdog = Watchdog(say)
        self.watchdog.start()
        self.heartbeat = QTimer(self, interval=100, timeout=self.watchdog.beat)
        self.heartbeat.start()
        self.timer = QTimer(self, interval=200, timeout=self.tick)
        self.timer.start()
        self.call_check = Latest("call check", self)
        self.call_timer = QTimer(self, interval=2000, timeout=self.detect_call)
        self.call_timer.start()
        self.queue.load()
        if self.queue.waiting:
            say("Going on with %d recording(s) to transcribe" % len(self.queue.waiting))
            QTimer.singleShot(5000, self.transcribe_next)
        QTimer.singleShot(15000, self.shrink_next)   # WAVs left from before, one at a time
        QTimer.singleShot(20000, self.index_meaning)
        # A new version: asked of GitHub at most once a week (update.py), first a minute in.
        QTimer.singleShot(60000, self.check_update)
        self.update_timer = QTimer(self, interval=6 * 3600 * 1000, timeout=self.check_update)
        self.update_timer.start()
        if first:
            QTimer.singleShot(0, self.welcome)
        elif sys.platform != "win32":   # Ctrl+Alt+M came in 0.7.0: set up once for earlier users
            QTimer.singleShot(3000, lambda: say("Shortcut %s: %s" % (shortcut.MARK_KEYS, shortcut.register_mark()[1])))
        self.show_state()
        self.show_panel()
        # The launcher's window closes once this one has been drawn: no gap between them.
        QTimer.singleShot(300, tell_launcher)
        self.keep_ready()   # started on the launcher: the panel does not wait for it

    # ------------------------------------------------------------ first start, settings
    def keys(self):
        """The shortcut as the screens show it: "" where it cannot be set up, or (Windows) another
        app holds it."""
        if sys.platform == "win32":
            return self.s.shortcut if self.keys_got.get("toggle") == "ready" else ""
        return self.s.shortcut if shortcut.available() else ""

    def mark_keys(self):
        if sys.platform == "win32":
            return shortcut.MARK_KEYS if self.keys_got.get("mark") == "ready" else ""
        return shortcut.MARK_KEYS if self.keys() else ""

    def welcome(self):
        w = Welcome(self.keys())
        w.exec()
        self.s.only_me = w.only_me
        self.s.save()
        say("First start: record %s" % ("only me" if w.only_me else "me and the others"))
        if detect.autostart_supported():
            detect.set_autostart(True)   # calls are recorded only while the app runs
        if sys.platform != "win32":   # Windows: winkeys, at each start
            ok, text = shortcut.register(self.s.shortcut)
            say("Shortcut %s: %s" % (self.s.shortcut, text))
            say("Shortcut %s: %s" % (shortcut.MARK_KEYS, shortcut.register_mark()[1]))

    def make_settings(self):
        """The devices are the engine's last list, made again as Settings opens: a headset plugged
        in since shows a moment later."""
        d = SettingsDialog(self.s, recording=self.state in ("Recording", "Starting"), keys_work=bool(self.keys()),
                           system_lang=system_language(), speakers=self.engine.speakers, mics=self.engine.mics,
                           meter=self.engine.meter)
        fresh = lambda: d.devices_changed(self.engine.speakers, self.engine.mics)
        self.engine.devices_changed.connect(fresh)
        d.finished.connect(lambda _r: self.engine.devices_changed.disconnect(fresh))
        self.engine.refresh_devices()
        return d

    def settings(self):
        d = self.make_settings()
        d.write_note.connect(self.write_note)
        self.settings_dialog = d
        d.open_log.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_path()))))
        d.open_folder.connect(lambda folder: QDesktopServices.openUrl(QUrl.fromLocalFile(folder or self.s.folder)))
        d.copy_report.connect(self.copy_report)
        d.restart.connect(self.restart)
        d.change_shortcut.connect(lambda: shortcut.open_settings(self.s.shortcut))
        d.uninstall.connect(lambda: (d.reject(), QTimer.singleShot(0, self.uninstall)))
        accepted = d.exec()
        self.settings_dialog = None
        if accepted:
            self.s = d.values()
            if detect.autostart_supported() and d.autostart is not None:
                detect.set_autostart(d.autostart.isChecked())
            if not self.s.keep_models:
                self.let_models_go()   # the memory back now, not at the next job
            self.s.save()
            say("Settings saved: folder %s, %s, mic %s, speakers %s" % (
                self.s.folder, "only me" if self.s.only_me else "me and the others",
                self.s.microphone_name or "default", self.s.speakers_name or "all"))
            self.show_state()

    # ------------------------------------------------------------ recording
    def toggle(self):
        if self.state in ("Recording", "Starting"):
            self.stop()
        elif self.state == "Saving":
            self.show_panel()
        elif self.state == "Asking":
            self.ask_next()
        else:   # Record, or the shortcut: asks; They agreed: Record is next
            self.ask()

    def ask(self, app=""):
        """Before every recording, by hand or for a call: nothing records until the user says
        the others agreed. app: the call's app; "" for Record or the shortcut. The capture
        helper starts loading meanwhile."""
        self.state, self.ask_app = "Asking", app
        say("Asking first%s" % (" for the call in " + app if app else ""))
        self.ready_capture()
        self.show_state()
        self.show_panel()

    def ask_next(self):
        """They agreed: Record starts the recording."""
        if self.state != "Asking":
            return
        app = self.ask_app
        say("They agreed: record")
        self.state = "Ready"
        self.start(title="Call in " + app if app else "")
        if app and self.state == "Starting":
            self.for_call = True   # stops by itself a minute after the call ends
            self.show_state()

    def cancel_ask(self):
        """× (or closing the panel) while asking: nothing is recorded."""
        if self.state != "Asking":
            return
        say("Not recorded: the user said no")
        self.state, self.ask_app = "Ready", ""
        self.drop_ready_capture()   # closes the devices it opened
        self.keep_ready()
        self.show_state()

    def capture_opts(self):
        """Who is recorded, from which devices: sent with "open", so a change in Settings or a
        call starting after the helper loaded needs no new one."""
        return {"mic": self.s.microphone, "speakers": self.s.speakers, "only_me": self.s.only_me}

    def keep_ready(self):
        """The capture helper, loaded with the app and again after each recording: loading takes
        seconds on some PCs (numpy's DLLs), and a click on They agreed waited for it (0.17.6).
        Loaded, it opens nothing until the panel asks."""
        if self.closing or (self.spare is not None and self.spare.running):
            return
        self.drop_ready_capture()
        self.spare = child.Child()
        self.spare.start(child.python("localrecorder.capture", "--ready"))

    def ready_capture(self):
        """While the app asks first, the helper opens the devices and throws away what they
        hear, so the recording starts the instant start() says go (0.17.5). Nothing is written
        before that. A change of who is recorded since it opened them: a new helper."""
        opts = self.capture_opts()
        if self.spare_opened is not None and self.spare_opened != opts:
            self.drop_ready_capture()
        self.keep_ready()
        if self.spare_opened is None:
            self.spare.write("open %s\n" % json.dumps(opts))
            self.spare_opened = opts

    def drop_ready_capture(self):
        spare, self.spare, self.spare_opened = self.spare, None, None
        if spare is not None and spare.running:
            spare.write("quit\n")
            spare.close_input()   # it ends by itself, closing what it opened

    def start(self, title=""):
        if self.cap is not None:
            return
        self.phase = ""
        self.for_call = False
        if not self.continuing:
            self.session_start, self.stop_at, self.warned = 0.0, states.LIMIT_MIN, False
        try:
            folder = Path(self.s.folder)
            folder.mkdir(parents=True, exist_ok=True)
            import shutil
            if shutil.disk_usage(folder).free < 512 * 2**20:
                raise RuntimeError("Less than 512 MB free. Choose another folder in Settings.")
            probe = folder / (".write-test-%d" % os.getpid())
            probe.write_text("test")
            probe.unlink()
        except Exception as e:
            say("Cannot start recording: %s" % e)
            self.attention("Cannot start recording", str(e))
            return
        self.rec_path = naming.new_recording(folder, self.pending_title or title)
        self.marks = []
        say("Start recording: %s%s%s%s" % (self.rec_path, ", microphone " + self.s.microphone_name if self.s.microphone else "",
                                           ", speakers " + self.s.speakers_name if self.s.speakers else "", ", only me" if self.s.only_me else ""))
        self.ready_capture()   # opened while asking; a next part without asking opens now
        self.cap, self.spare, self.spare_opened = self.spare, None, None
        self.cap_final = False
        self.cap.line.connect(self.capture_line)
        self.cap.finished.connect(self.capture_finished)
        self.cap.write("go %s\n" % self.rec_path)
        self.started_at = time.monotonic()
        QTimer.singleShot(5000, self.keep_ready)   # the next one loads while this records
        self.state = "Starting"
        self.panel.set_recording(True, self.s.only_me)
        self.panel.set_note_tip(announce.current(system_language()))
        self.show_state()
        self.show_panel()

    def stop(self):
        if self.state not in ("Recording", "Starting") or self.cap is None:
            return
        say("Stop recording")
        self.stop_live()   # first: it lets go of the file before the capture renames it
        self.cap.write("stop\n")
        self.phase = ""
        self.state = "Saving"
        self.show_state()

    def second_button(self):
        """The panel's second button: Keep going."""
        if self.phase == "Ending":
            self.phase = ""
            self.for_call = False   # from now on it stops when you say
            say("Keep going after the call ended")
            self.show_state()
        elif self.phase == "Limit":
            self.keep_going()

    def keep_going(self):
        if self.phase != "Limit":
            return
        self.stop_at += states.LIMIT_MIN
        self.warned = False
        self.phase = ""
        say("Keep going: the limit is now %d min" % self.stop_at)
        self.show_state()

    def capture_line(self, line):
        if self.cap is None:
            return
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if "levels" in msg:
            self.levels = tuple(msg["levels"])
            self.panel.set_levels(*self.levels)
            return
        st = msg.get("state")
        if st == "Recording" and self.state == "Starting":
            say("Recording %.1f s after Start" % (time.monotonic() - self.started_at))
            self.state = "Recording"
            self.start_live()
            self.part_start = time.monotonic()
            if not self.session_start:
                self.session_start = time.monotonic()
            self.show_state()
        elif st in ("Saved", "Incomplete"):
            self.cap_final = True
            self.saved(Path(msg["path"]), st, msg.get("note", ""), msg.get("full", False))
        elif st == "Error":
            self.cap_final = True
            self.stop_live()
            say("Recording failed: %s" % msg.get("detail"))
            self.attention("Recording failed", msg.get("detail", ""))

    def capture_finished(self, code, err):
        self.stop_live()
        cap, self.cap = self.cap, None
        if cap is not None and err:
            say("Capture helper said: " + err[-2000:])
        if not self.cap_final and self.state in ("Recording", "Starting", "Saving"):
            say("The capture helper closed while %s, without saying why (exit %s)" % (self.state, code))
            self.attention("Recording stopped", "Look in the recording folder for rescued audio.")
        if self.continuing and self.state == "Ready":
            self.start()
            if self.state == "Starting":
                self.phase = self.next_phase or "Next"
                self.for_call = self.next_phase == "Again" or self.for_call_kept
            self.continuing = False
            self.next_phase = ""
        if self.closing and self.cap is None:
            self.exit_now()
        elif self.cap is None:
            self.keep_ready()   # one that died while this recorded

    def saved(self, path, kind, note, full):
        minutes = (time.monotonic() - self.session_start) / 60 if self.session_start else 0
        by_itself = self.state == "Recording"   # Stop goes through Saving
        nxt = full and kind == "Saved" and minutes < self.stop_at
        # A part that stopped early while the call is still on: go on in a new part at once.
        again = kind == "Incomplete" and by_itself and bool(self.call.active)
        self.for_call_kept = self.for_call
        self.stop_live()
        if self.pending_title:
            new = naming.rename_recording(path, self.pending_title)
            say(("Renamed to %s" % new) if new else "Could not rename to '%s'" % self.pending_title)
            path = new or path
            if not nxt:
                self.pending_title = ""
        if self.rec_path:
            live.adopt(self.rec_path, path, app_dir())
        if self.marks:
            try:
                marks.write(path, self.marks)
                say("Marks saved: %d" % len(self.marks))
            except OSError as e:
                say("Could not save the marks: %s" % e)
            self.marks = []
        self.s.latest = str(path)
        self.s.save()
        self.state = "Ready"
        self.phase = ""
        self.panel.set_recording(False)
        self.show_state()
        if not (nxt or again) and self.panel.isVisible():
            self.panel.hide()
        self.open_notice(str(path), note)
        QTimer.singleShot(100, lambda p=str(path): self.start_checked(p, auto=True))
        if nxt or again:
            say("The file is full: the session goes on in a new part" if nxt else
                "The recording stopped early during a call: starting again")
            self.next_phase = "" if nxt else "Again"
            self.continuing = True   # starts when the helper has exited

    def start_live(self):
        """Writes down the recording while it runs, one core per side (DESIGN.md section 26)."""
        self.stop_live()
        self.live = child.Child()
        self.live.start(child.python("localrecorder.live", str(self.rec_path), str(app_dir())), low_priority=True)

    def stop_live(self):
        """Never waits: its parts are always whole, and it reads the file letting others rename it."""
        proc, self.live = self.live, None
        if proc is not None:
            proc.kill()

    def attention(self, status, detail):
        self.state = "Attention required"
        self.phase = ""
        self.pending_title = ""
        self.panel.set_recording(False)
        self.panel.set_lines(status, detail)
        self.panel.set_buttons("Record")
        self.show_panel()
        self.notify("%s. %s" % (status, detail), warning=True)
        self.state = "Ready"

    def title_now(self):
        if self.pending_title:
            return self.pending_title
        if self.rec_path:
            return naming.recording_title(naming.final_path(self.rec_path, "Saved"))[0]
        return "Recording"

    def mark(self):
        """Bookmarks this moment (Bookmark on the panel, or Ctrl+Alt+M). Only while recording."""
        if self.state != "Recording" or not self.part_start:
            return
        self.marks.append(time.monotonic() - self.part_start)
        self.panel.set_marks(len(self.marks))
        say("Marked at %.1f s" % self.marks[-1])

    def tell_others(self):
        lang = announce.suggested(system_language())
        QGuiApplication.clipboard().setText(announce.note(lang))
        say("Copy notice: copied (%s)" % lang)

    def rename(self, wav):
        """wav None: the recording being made; the name is given when it is saved."""
        busy = wav is not None and self.tx is not None and wav == self.tx_wav
        current = self.title_now() if wav is None else (busy and self.tx_rename) or naming.recording_title(Path(wav))[0]
        title, ok = QInputDialog.getText(None, "Rename recording", "Name", text=current)
        if not ok or not title.strip():
            return
        if wav is None:
            self.pending_title = title.strip()
            return
        if busy:   # the transcriber has the file: renamed when it is done
            self.tx_rename = title.strip()
            say("Rename to '%s' when the transcript is done" % self.tx_rename)
            self.update_notice()
            return
        win = self.players.get(wav)
        if win is not None:   # Windows will not rename a file that is open: once the engine let it go
            win.player.let_go(lambda: self.rename_file(wav, title))
            return
        self.rename_file(wav, title)

    def rename_file(self, wav, title):
        new = naming.rename_recording(Path(wav), title)
        if new is None:
            QMessageBox.information(None, "Rename", "A recording with that name is there already, or the file is in use.")
            return None
        say("Renamed to %s" % new)
        live.adopt(wav, new, app_dir())
        if self.tx_wav == wav:
            self.tx_wav = str(new)
        if self.nt_wav == wav:
            self.nt_wav = str(new)
        self.nt_waiting = [str(new) if w == wav else w for w in self.nt_waiting]
        self.hl_waiting = [str(new) if w == wav else w for w in self.hl_waiting]
        if self.hl_wav == wav:
            self.hl_wav = str(new)
        if wav in self.nt_failed:
            self.nt_failed[str(new)] = self.nt_failed.pop(wav)
        self.queue.waiting = [str(new) if w == wav else w for w in self.queue.waiting]
        if self.s.latest == wav:
            self.s.latest = str(new)
            self.s.save()
        if self.notice_wav == wav:
            self.notice_wav = str(new)
        if self.mine_wav == wav:
            self.mine_wav = str(new)
        win = self.players.pop(wav, None)
        if win is not None:
            self.players[str(new)] = win
            win.wav = win.player.path = str(new)
            name, when = naming.recording_title(new)
            win.set_title("%s · %s" % (name, when) if when else name)
        self.update_notice()
        return str(new)

    def apply_tx_rename(self, wav):
        """Returns the recording's path, renamed if a name was given while transcribing."""
        title, self.tx_rename = self.tx_rename, ""
        return (title and wav and self.rename_file(wav, title)) or wav

    def notify(self, text, warning=False):
        """A message for errors that need the user, and completion: from the tray, or where there
        is none, the desktop's notifications."""
        self.update_news = self.click_wav = ""   # a click on this message opens nothing
        if self.has_tray:
            self.tray.showMessage(NOTE_TITLE, text, QSystemTrayIcon.MessageIcon.Warning if warning else QSystemTrayIcon.MessageIcon.Information)
        elif __import__("shutil").which("notify-send"):
            child.detached(["notify-send", "--app-name", APP_NAME, "--urgency", "critical" if warning else "normal",
                            APP_NAME, text])

    def check_update(self):
        self.engine.check_update(VERSION)   # OpenSSL loads there, not here

    def tell_update(self, version):
        if not version:
            return
        say("New version on GitHub: %s" % version)
        self.notify(states.update_message(version) + ("" if self.has_tray else " " + update.PAGE))
        self.update_news = version

    def offer(self, wav, summary):
        """Summary ready (or, with none, Transcript ready): a click opens it."""
        name = naming.recording_title(Path(wav))[0]
        self.notify((states.summary_ready if summary else states.transcript_ready)(name, self.has_tray))
        self.click_wav = wav

    def message_clicked(self):
        """A click on the last tray message: the new version's page, or the recording it said
        was ready, in the transcript window (the summary first). By then a WAV may be an M4A."""
        if self.update_news:
            QDesktopServices.openUrl(QUrl(update.PAGE))
        elif self.click_wav:
            p = Path(self.click_wav)
            if not p.exists() and p.with_suffix(".m4a").exists():
                p = p.with_suffix(".m4a")
            self.open_player(str(p))

    def panel_hidden(self):
        """Hide on the panel: each time, a note by the clock says where the app went. While
        asking first, hiding it says no."""
        self.cancel_ask()
        if self.has_tray:
            self.hidden.show_near_tray()

    def tell_tray(self):
        """The first time a window is closed, say the app goes on in the tray."""
        if self.s.told_tray:
            return
        self.s.told_tray = True
        self.s.save()
        if self.has_tray:
            self.tray.showMessage(NOTE_TITLE, states.TRAY_TOAST[1])

    def recover(self):
        """Recordings left unfinished by a crash or power loss get their sizes repaired and the
        name " - Recovered incomplete". One that cannot be repaired is left as it is."""
        try:
            partials = list(Path(self.s.folder).glob("*.partial.wav"))
        except OSError:
            return
        for p in partials:
            if wav.recover(p):
                final = naming.final_path(p, "Recovered")
                try:
                    p.rename(final)
                    say("Recovered %s" % final)
                except OSError as e:
                    say("Could not rename recovered %s: %s" % (p, e))
            else:
                say("Left as it is, not a recording this app can repair: %s" % p)

    # ------------------------------------------------------------ the 200 ms tick
    def tick(self):
        if self.state == "Recording":
            seconds = time.monotonic() - (self.session_start or time.monotonic())
            step = states.limit_step(seconds / 60, self.stop_at, self.warned)
            if step == "warn":
                self.warned = True
                self.phase = "Limit"
                say("Time limit in 30 min: asked to keep going")
                self.show_panel()
                self.notify("The recording stops at %s. Click Keep going on the panel to record 4 more hours."
                            % states.limit_clock(self.stop_at))
            elif step == "stop":
                say("Time limit reached after %d min: stop" % self.stop_at)
                self.stop()
            if self.phase == "Ending" and time.monotonic() >= self.ends_at:
                say("A minute after the call ended: stop")
                self.stop()
            self.show_state()
        if self.tx_state == "Working" and self.notice.isVisible() and self.notice_wav == self.tx_wav:
            self.update_notice()
        free = self.nt is None and self.hl is None and self.an is None   # one local AI at a time
        nxt = self.next_notes()
        if free and nxt and self.state == "Ready" and self.tx_state != "Working":
            self.nt_waiting.remove(nxt)
            self.start_notes(nxt)
        elif free and self.hl_waiting and self.state == "Ready" and self.tx_state != "Working":
            self.start_naming(self.hl_waiting.pop(0))

    def show_state(self):
        if self.state == "Asking":
            v = states.ask_lines(self.ask_app)
            self.panel.set_note_tip(announce.current(system_language()))
            self.tray.setIcon(self.icons["idle"])
        elif self.state == "Recording":
            el = states.elapsed_text(time.monotonic() - (self.session_start or time.monotonic()))
            v = states.recording_lines(el, self.phase, self.stop_at, self.call_app,
                                       max(0, round(self.ends_at - time.monotonic())))
            self.tray.setToolTip("%s\nRecording: %s" % (APP_NAME, el))
            self.tray.setIcon(self.icons["recording"])
        else:
            v = states.panel_lines(self.state)
            line = states.tray_status(self.tx_state == "Working", self.tx_step, self.tx_percent)
            self.tray.setToolTip(APP_NAME + ("\n" + line if line else ""))
            self.tray.setIcon(self.icons["recording"] if self.state in ("Starting", "Saving") else
                              tray_icon("progress", self.tx_percent if self.tx_step > 2 else -1) if self.tx_state == "Working" else self.icons["idle"])
        self.panel.show_lines(v)
        self.panel.set_keys(self.keys(), self.mark_keys())
        self.notice.keep_on_top(self.state in ("Starting", "Recording"))   # else others may cover it

    # ------------------------------------------------------------ calls
    def detect_call(self):
        """Every 2 s. A call starting asks first, on the panel: They agreed: Record, one click.
        When it ends, a question not answered goes away, and a recording started for it
        stops by itself a minute later unless Keep going."""
        if not self.s.detect or self.call_check.busy or not detect.available():
            return   # the last check still running (a stuck sound system): this poll is skipped
        mine = {os.getpid()} | ({self.cap.pid} if self.cap is not None and self.cap.pid else set())
        # Asking the sound system (pactl, the registry) can take seconds: off the window thread.
        self.call_check.run(lambda: detect.current_call(mine), self.call_seen)

    def call_seen(self, now):
        event = self.call.feed(now)
        if event is None:
            return
        kind, app = event
        say("Call %s in %s" % (kind, app))
        recording = self.state in ("Recording", "Starting")
        if kind == "started":
            self.call_app = app
            if self.state == "Ready":
                self.ask(app)
            elif recording and self.phase == "Ending":
                self.phase = ""   # back in the call: no stop
                self.show_state()
        elif self.state == "Asking" and self.ask_app:
            self.cancel_ask()   # the call ended before they agreed
            self.panel.hide()
        elif recording:
            if self.for_call:
                self.phase, self.ends_at = "Ending", time.monotonic() + 60
            else:
                self.phase = "Ended"
            self.show_panel()
            self.show_state()

    def show_panel(self):
        """Always by the tray, as a notification is: where it was left could be the middle of
        the screen. Dragged, it stays there until hidden."""
        if not self.panel.isVisible():
            self.panel.show_near_tray()

    # ------------------------------------------------------------ transcribing
    def notice_tx(self, wav):
        if wav in self.queue.waiting:
            return "queued"
        if wav == self.tx_wav and self.tx_state == "Working":
            return "busy"
        if wav == self.tx_wav and self.tx_state == "Error":
            return "failed"
        return "ready" if naming.transcript_path(Path(wav), "txt").exists() else ""

    def open_notice(self, wav, note=""):
        """The recording window, by the tray; for a recording with a transcript, the transcript
        window."""
        if self.notice_tx(wav) == "ready":
            self.open_player(wav)
            return
        self.notice_wav = wav
        self.notice_note = note
        self.update_notice()
        self.notice.show_near_tray()
        QTimer.singleShot(0, lambda: say("Recording window shown"))   # after it is drawn: times a slow show

    def update_notice(self):
        wav = self.notice_wav
        if not wav:
            return
        tx = self.notice_tx(wav)
        summary = self.summary_of(wav) if tx == "ready" else ""
        from . import notes
        # Your notes: until the summary is being written; then the recording window has it.
        mine = states.mine_link(bool(notes.read_mine(wav))) if summary in ("", "waiting") else ""
        if tx == "ready" and not summary:
            self.notice.hide()   # no summary comes: nothing left to wait for
            return
        if tx == "ready":
            # It stays until the summary is there (2026-12-06), so nothing goes quiet in between.
            # Nothing opens by itself: its button opens it (mockup C, 2026-12-05).
            v = states.summary_view(summary)
            name, when = naming.recording_title(Path(wav))
            line, percent = "", None
            if summary in ("waiting", "busy"):
                line = states.summary_line(self.nt_part, self.nt_parts, self.nt_download) if summary == "busy" else states.summary_line(0, 0)
                percent = round(100 * self.nt_part / self.nt_parts) if summary == "busy" and self.nt_parts else -1
                if summary == "waiting" and self.mine_box is not None and self.mine_wav == wav:
                    line, percent = states.MINE_WAITS, None
            self.notice.show_view(v.heading, name, when, True, v.primary, line, percent, mine)
            return
        kind = "Incomplete" if naming.is_incomplete(Path(wav)) else "Saved"
        v = states.notice_view(kind, tx)
        name, when = naming.recording_title(Path(wav))
        if tx == "busy" and self.tx_rename:
            name = self.tx_rename
        note = getattr(self, "notice_note", "") if tx == "" else ""
        when = "\n".join(x for x in (when, note) if x)
        line, percent = "", None
        if tx == "busy":
            minutes = (time.monotonic() - self.tx_started) / 60
            line = states.transcribe_line(self.tx_step, self.tx_percent, minutes, self.tx_download)
            if self.tx_step > 2 and self.tx_download:
                line += "\n" + self.tx_download
            percent = self.tx_percent if self.tx_step > 2 else -1
        elif tx == "queued":
            line = "Number %d in line. It starts by itself." % (self.queue.waiting.index(wav) + 1)
        elif tx == "failed":
            line = self.tx_error
        self.notice.show_view(v.heading, name, when, True, v.primary, line, percent, mine)

    def notice_primary(self):
        wav = self.notice_wav
        tx = self.notice_tx(wav)
        if tx == "queued":
            self.queue.remove(wav)
            say("Transcribe cancelled while waiting: %s" % wav)
            self.save_queue()
        elif tx == "busy":
            say("Transcribe cancelled: %s" % wav)
            self.stop_transcriber()
            self.save_queue()   # cancelled: not picked up again after a restart
            QTimer.singleShot(0, self.transcribe_next)
        elif tx == "ready":   # Open transcript, Open summary: this window's work is done
            self.open_player(wav)
            self.notice.hide()
            self.notice_wav = ""
            return
        else:
            self.start_checked(wav)
        self.update_notice()

    def open_recordings(self):
        """Every recording, and search across their transcripts: one window."""
        win = getattr(self, "recordings_window", None)
        if win is None:
            win = self.recordings_window = RecordingsWindow(Path(self.s.folder), similar=self.engine.similar)
            win.chosen.connect(lambda wav, i, q: self.open_player(wav, q, i))
            win.opened.connect(self.open_notice)
        win.folder = Path(self.s.folder)
        win.search()   # new transcripts since it was last open
        win.show()
        to_front(win)
        win.box.setFocus()

    def switch_recording(self, win, wav):
        """Recordings ▾ in a transcript window: the one picked takes its place. One not yet
        transcribed opens in the recording window, and this one stays."""
        if Path(wav).with_suffix("") == Path(win.wav).with_suffix(""):
            return
        if self.notice_tx(wav) != "ready":
            self.open_notice(wav)
            return
        at = win.geometry()
        win.close()
        self.open_player(wav, at=at)

    def open_player(self, wav, query="", line=-1, at=None):
        """The transcript to read, search and listen to; from Search recordings, at that line
        with the same words marked. Without its .srt (made by another tool), the text file opens
        instead."""
        from . import notes
        txt = lambda w: naming.transcript_path(Path(w), "txt")
        open_text = lambda w=wav: QDesktopServices.openUrl(QUrl.fromLocalFile(str(txt(w))))
        win = self.players.get(wav)
        if win is not None and win.isVisible():
            to_front(win)
            if line >= 0:
                win.find_and_play(query, line)
            return
        try:
            segs = transcript.parse_srt(naming.transcript_path(Path(wav), "srt").read_text(encoding="utf-8"))
            player = self.engine.player(wav)   # played by the engine
        except (OSError, ValueError) as e:
            say("Transcript player not available for %s (%s): opening the text file" % (wav, e))
            open_text()
            return
        name, when = naming.recording_title(Path(wav))
        title = "%s \u00b7 %s" % (name, when) if when else name
        # The window's recording may be renamed while it is open: each link asks for win.wav.
        win = TranscriptWindow(title, segs, player, lambda: self.state not in ("Recording", "Starting", "Saving"),
                               lambda: open_text(win.wav), lambda: self.transcribe_again(win.wav),
                               lambda: self.rename(win.wav), lambda: show_in_folder(win.wav), marks.read(wav),
                               lambda seconds: self.save_marks(win.wav, seconds), notes=notes.read(wav),
                               notes_status=self.notes_state(wav), save_notes=lambda n: self.keep_notes(win.wav, n),
                               write_notes=lambda: self.queue_notes(win.wav), notes_format=self.s.notes_format,
                               save_format=self.keep_format, highlights=marks.read_highlights(wav),
                               save_highlights=lambda items: self.save_highlights(win.wav, items),
                               name_highlights=lambda: self.queue_naming(win.wav),
                               recordings=lambda folder=Path(self.s.folder): naming.by_time(folder),
                               mine=notes.read_mine(wav), save_mine=lambda text: notes.write_mine(win.wav, text),
                               name_voice=lambda speaker: self.name_voice(win, speaker))
        win.switch.connect(lambda other: self.switch_recording(win, other))
        win.all_recordings.connect(self.open_recordings)
        if at is not None:
            win.setGeometry(at)   # switched from another: in its place
        win.wav = wav
        self.players[wav] = win
        self.show_notes(wav)
        win.closed.connect(lambda: (self.engine.drop(win.player), QTimer.singleShot(1000, self.shrink_next)))
        win.show()
        to_front(win)   # opened from a notification: in front, not behind what was there
        if self.notice_wav == wav and self.notice_tx(wav) == "ready":
            self.notice.hide()   # the recording window waited for this: its work is done
            self.notice_wav = ""
        if line >= 0:
            win.find_and_play(query, line)
        say("Transcript player opened: %s (%d lines)" % (wav, len(segs)))

    def name_voice(self, win, speaker):
        """A voice's heading was clicked in a transcript: who is it? The name goes into this
        transcript, its to-dos, and the list of voices, so later calls know it (mockup B,
        2026-12-10). The log says that a voice was named, never the name."""
        from . import notes, voices
        if self.tx is not None and Path(win.wav).with_suffix("") == Path(self.tx_wav).with_suffix(""):
            return   # being transcribed again: its transcript is about to be replaced
        current = "" if voices.is_unknown(speaker) else speaker
        name, ok = QInputDialog.getText(win, TITLE, states.NAME_VOICE, text=current)
        name = voices.clean_name(name) if ok else ""
        if not name or name == speaker:
            return
        try:
            segs = voices.name_voice(win.wav, speaker, name)
        except (OSError, ValueError) as e:
            say("Could not name the voice: %s" % e)
            QMessageBox.information(win, TITLE, "The transcript could not be changed. Is it open in another app?")
            return
        say("A voice was named in %s" % win.wav)
        win.set_segments(segs)
        n = notes.read(win.wav)
        if n is not None:
            win.set_notes(n)

    def save_marks(self, wav, seconds):
        """A mark was moved in the transcript: kept beside the recording."""
        try:
            marks.write(wav, seconds)
            say("Marks moved: %s" % ", ".join("%.1f" % t for t in sorted(seconds)))
        except OSError as e:
            say("Could not save the marks: %s" % e)

    def transcribe_again(self, wav):
        if QMessageBox.question(None, "Transcribe again", "Make a new transcript? It replaces the one you have now.") == QMessageBox.StandardButton.Yes:
            self.start_checked(wav)
            self.open_notice(wav)

    def start_checked(self, wav, auto=False):
        if not Path(wav).exists():
            if not auto:
                QMessageBox.information(None, "Transcribe", "The recording is no longer in its folder, so it cannot be transcribed.")
            return
        busy = self.tx_state == "Working"
        place = self.queue.place(wav, self.tx_wav, busy)
        if place:
            say("Transcribe waits, number %d in line: %s" % (place, wav))
            self.save_queue()
        elif not busy:
            self.start_transcribe(wav)
        self.update_notice()

    def run_helper(self, kind, module, args, on_line, on_done):
        """A job for the transcriber (kind "tx") or the notes helper ("ai"). With Keep the AI
        loaded, the helper of that kind left from the last job gets it on stdin, its model still
        loaded, and is kept again after; otherwise one helper per job, which ends with it.
        on_line(proc, line) for each line; on_done(proc, code, err) once, when the job ends."""
        keep = self.s.keep_models
        proc = self.kept.pop(kind, None)
        if proc is not None and not (keep and proc.running):
            proc.close_input()   # the setting was turned off: it ends, and the memory is free
            proc = None
        if proc is None:
            proc = child.Child()
            stay = ["--stay"] + (["--from-app"] if kind == "ai" else [])
            proc.start(child.python(module, *(stay if keep else args)))
        ended = []

        def line(text):
            if ended:
                return
            on_line(proc, text)
            end = job_end(text) if keep else ""
            if end:
                ended.append(1)
                self.park(kind, proc)
                on_done(proc, 0 if end == "Done" else 1, "")

        def finished(code, err):
            if not ended:
                ended.append(1)
                on_done(proc, code, err)
        proc.line.connect(line)
        proc.finished.connect(finished)
        if keep:
            proc.write(json.dumps(args) + "\n")
        return proc

    def park(self, kind, proc):
        """A job done with Keep the AI loaded: the helper waits, loaded, for the next one."""
        proc.line.disconnect()
        proc.finished.disconnect()
        if not self.s.keep_models or not proc.running:
            proc.close_input()
            return
        old, self.kept[kind] = self.kept.get(kind), proc
        if old is not None:
            old.close_input()
        proc.finished.connect(lambda *_: self.kept.get(kind) is proc and self.kept.pop(kind))

    def let_models_go(self):
        """Keep the AI loaded turned off, or the app exits: the waiting helpers end."""
        for kind in list(self.kept):
            self.kept.pop(kind).close_input()

    def start_transcribe(self, wav):
        hint = naming.recording_title(Path(wav))[0]
        hint = "" if hint == "Recording" else hint
        self.tx_wav, self.tx_state, self.tx_step, self.tx_percent = wav, "Working", 1, 0
        self.tx_download, self.tx_error, self.tx_started = "", "", time.monotonic()
        self.tx_rename = ""
        say("Transcribe %s" % wav)
        self.tx = self.run_helper("tx", "localrecorder.transcribe",
                                  [wav, str(self.tx_tsv), "--hint", hint,
                                   "--threads", str(thread_count(recording=self.state != "Ready"))],
                                  self.transcribe_line, self.transcribe_finished)
        self.save_queue()
        self.show_state()
        self.update_notice()

    def transcribe_line(self, proc, line):
        if proc is not self.tx:
            return   # one cancelled: what it says no longer counts
        try:
            msg = json.loads(line)
        except ValueError:
            return
        st = msg.get("state")
        if st == "Working":
            self.tx_step, self.tx_percent = msg.get("step", 1), int(msg.get("percent", 0))
            self.tx_download = msg.get("download", "")
        elif st == "Done":
            self.tx_done = True
            self.tx_language = msg.get("language", "")
        elif st == "Error":
            self.tx_error = msg.get("detail", "")
        self.show_state()

    def transcribe_finished(self, proc, code, err):
        if proc is not self.tx:
            return
        self.tx = None
        wav = self.tx_wav
        if self.tx_done:
            self.tx_done = False
            self.tx_crashes.pop(wav, None)
            try:
                txt = transcript.write(Path(wav), self.tx_tsv)
                self.tx_state = ""
                say("Transcript ready: %s" % txt)
                announce.heard(self.tx_language)
                wav = self.apply_tx_rename(wav)
                self.queue_notes(wav)   # Summary ready says it is done
            except Exception as e:
                self.tx_state, self.tx_error = "Error", "Could not write the transcript: %s" % e
        elif self.tx_state == "Working":
            if err:
                say("Transcriber said: " + err[-3000:])
            tries = self.tx_crashes.get(wav, 0)
            if not self.tx_error and tries < CRASH_RETRIES:
                # It died without a word: a crash in the speech engine. The next try goes on from
                # the saved sides with fewer pieces at once (transcribe.sizes_after_crash).
                self.tx_crashes[wav] = tries + 1
                say("The transcriber stopped (exit %s); trying again" % code)
                self.start_transcribe(wav)
                return
            self.tx_crashes.pop(wav, None)
            self.tx_state = "Error"
            self.tx_error = self.tx_error or "The transcriber stopped (exit %s). The log has the details." % code
            say("Transcription failed: %s" % self.tx_error)
            self.notify("Transcription failed: " + self.tx_error, warning=True)
        self.apply_tx_rename(wav)
        self.save_queue()
        self.show_state()
        self.update_notice()
        QTimer.singleShot(0, self.transcribe_next)
        QTimer.singleShot(1000, self.shrink_next)
        self.index_meaning()

    def stop_transcriber(self):
        proc, self.tx = self.tx, None
        self.tx_state = ""
        if proc is not None:
            proc.kill()   # what it says from now on is ignored: it is no longer self.tx
            title, wav, self.tx_rename = self.tx_rename, self.tx_wav, ""
            if title and not proc.running:
                self.rename_file(wav, title)
            elif title:   # once it has let the file go
                proc.finished.connect(lambda _c, _e: self.rename_file(wav, title))
        self.show_state()

    # ------------------------------------------------------------ notes
    def notes_state(self, wav):
        if self.nt is not None and wav == self.nt_wav:
            return "busy"
        if wav in self.nt_waiting:
            return "waiting"
        return "failed" if wav in self.nt_failed else ""

    def summary_of(self, wav):
        """For the recording window: waiting, busy, failed, ready, or "" (none coming)."""
        from . import notes
        return self.notes_state(wav) or ("ready" if notes.path(wav).exists() else "")

    def notice_follows(self, wav):
        """The recording window shows wav's summary coming: Summary ready is said there."""
        return self.notice.isVisible() and self.notice_wav == wav

    def show_notes(self, wav):
        """The open transcript window of wav, and the recording window, told how far its
        summary is."""
        if self.notice_wav == wav:
            self.update_notice()
        win = self.players.get(wav)
        if win is not None:
            busy = self.notes_state(wav) == "busy"
            win.show_notes_status(self.notes_state(wav), self.nt_part if busy else 0, self.nt_parts if busy else 0,
                                  self.nt_download if busy else "", self.nt_failed.get(wav, ""))

    def next_notes(self):
        """The next summary to write: not one whose Your notes box is open."""
        held = Path(self.mine_wav).with_suffix("") if self.mine_wav else None
        return next((w for w in self.nt_waiting if Path(w).with_suffix("") != held), None)

    def edit_mine(self):
        """Your notes, from the window after Stop (mockup A, 2026-12-09). Its summary waits
        until Save or Cancel; Save keeps them beside the recording for it."""
        from . import notes
        from .windows import TextDialog
        if self.mine_box is not None:
            to_front(self.mine_box)
            return
        wav = self.mine_wav = self.notice_wav
        say("Your notes: summary waits for %s" % wav)
        box = self.mine_box = TextDialog(None, states.MINE, states.MINE_TIP, notes.read_mine(wav), states.mine_note)

        def done(result):
            if result:
                notes.write_mine(self.mine_wav, box.text.toPlainText())
                say("Your notes saved for %s" % self.mine_wav)
            self.mine_wav, self.mine_box = "", None
            self.update_notice()
        box.finished.connect(done)
        box.show()
        to_front(box)
        self.update_notice()

    def queue_notes(self, wav):
        """After a transcript (or Write summary / Try again): its notes, when the app is free."""
        busy = self.nt is not None and self.nt_wav == wav
        if busy or wav in self.nt_waiting or not naming.transcript_path(Path(wav), "srt").exists():
            return
        self.nt_failed.pop(wav, None)
        self.nt_waiting.append(wav)
        say("Summary waits: %s" % wav)
        self.show_notes(wav)

    def start_notes(self, wav):
        self.nt_wav, self.nt_part, self.nt_parts, self.nt_download = wav, 0, 0, ""
        self.nt_error, self.nt_done = "", False
        self.nt_out.unlink(missing_ok=True)
        say("Summary %s" % wav)
        lang = announce.wanted()   # a call heard in a language with no note yet: written while the server is up
        self.nt = self.run_helper("ai", "localrecorder.notes",
                                  [str(naming.transcript_path(Path(wav), "srt")), str(self.nt_out),
                                   "--from-app", *(["--announce", lang] if lang else [])],
                                  lambda p, line: p is self.nt and self.notes_line(line),
                                  lambda p, code, err: p is self.nt and self.notes_finished(code, err))
        self.show_notes(wav)

    def notes_line(self, line):
        try:
            msg = json.loads(line)
        except ValueError:
            return
        st = msg.get("state")
        if st == "Working":
            self.nt_part, self.nt_parts = msg.get("part", 0), msg.get("parts", 0)
            self.nt_download = msg.get("download", "")
        elif st == "Done":
            self.nt_done = True
        elif st == "Error":
            self.nt_error = msg.get("detail", "")
        elif st == "Announce":
            self.got_note(msg.get("language", ""), msg.get("text", ""))
        self.show_notes(self.nt_wav)

    def notes_finished(self, code, err):
        self.nt = None
        wav = self.nt_wav
        win = self.players.get(wav)
        try:
            if not self.nt_done:
                raise RuntimeError(self.nt_error or "It stopped (exit %s). The log has the details." % code)
            from . import notes
            n = json.loads(self.nt_out.read_text(encoding="utf-8"))
            notes.write(wav, n)
            say("Summary ready: %s" % notes.path(wav))
            if win is not None:
                win.set_notes(n)
            if (win is None or not win.isVisible()) and not self.notice_follows(wav):
                self.offer(wav, summary=True)
        except Exception as e:
            if err:
                say("Notes helper said: " + err[-3000:])
            self.nt_failed[wav] = str(e)
            say("Summary failed: %s" % e)
            if (win is None or not win.isVisible()) and not self.notice_follows(wav):
                self.offer(wav, summary=False)   # no summary: the transcript is ready all the same
        self.show_notes(wav)
        QTimer.singleShot(1000, self.shrink_next)   # it waited for the summary

    def got_note(self, lang, text):
        """The local AI wrote the note in lang: kept, and shown in Settings if it is open."""
        if not lang or not text:
            return
        announce.set_note(lang, text)
        say("Announcement written in %s" % lang)
        if self.settings_dialog is not None:
            self.settings_dialog.set_note(lang, text)

    def write_note(self, lang):
        """Write it with local AI, in Settings. One local AI at a time: not while a summary is written."""
        d = self.settings_dialog
        if self.nt is not None or self.an is not None or self.hl is not None:
            if d is not None:
                d.writing(lang, True, "Busy with a summary")
                QTimer.singleShot(3000, lambda: self.settings_dialog and self.settings_dialog.writing(lang, False))
            return
        if d is not None:
            d.writing(lang, True)
        self.an_lang = lang
        self.an = self.run_helper("ai", "localrecorder.notes", ["--announce", lang, "--from-app"],
                                  lambda p, line: p is self.an and self.note_line(line),
                                  lambda p, _code, _err: p is self.an and self.note_finished())
        say("Announcement: writing it in %s" % lang)

    def note_line(self, line):
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if msg.get("state") == "Announce":
            self.got_note(msg.get("language", ""), msg.get("text", ""))
        elif msg.get("state") == "Working" and msg.get("download") and self.settings_dialog is not None:
            self.settings_dialog.writing(self.an_lang, True, msg["download"])
        elif msg.get("state") == "Error":
            say("Announcement failed: %s" % msg.get("detail", ""))

    def note_finished(self):
        self.an = None
        if self.settings_dialog is not None:
            self.settings_dialog.writing(self.an_lang, False)

    # ------------------------------------------------------------ naming highlights
    def queue_naming(self, wav):
        """A highlight was made: the local AI names it when the app is free."""
        if wav not in self.hl_waiting and naming.transcript_path(Path(wav), "srt").exists():
            self.hl_waiting.append(wav)
            say("Highlight names wait: %s" % wav)

    def start_naming(self, wav):
        self.hl_wav = wav
        say("Highlight names %s" % wav)
        self.hl = self.run_helper("ai", "localrecorder.notes",
                                  ["--highlights", str(marks.highlights_path(wav)),
                                   str(naming.transcript_path(Path(wav), "srt")), "--from-app"],
                                  lambda p, line: p is self.hl and self.naming_line(line),
                                  lambda p, _code, err: p is self.hl and self.naming_finished(err))

    def naming_line(self, line):
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if msg.get("state") == "Highlight":
            try:
                if marks.set_highlight_title(self.hl_wav, msg["from"], msg["to"], msg.get("title", "")):
                    say("Highlight named: %s" % msg.get("title", ""))
            except (OSError, KeyError) as e:
                say("Could not keep a highlight's name: %r" % e)
            same = Path(self.hl_wav).with_suffix("")   # the window may have the M4A by now
            for win in self.players.values():
                if Path(win.wav).with_suffix("") == same and win.isVisible():
                    win.set_highlights(marks.read_highlights(win.wav))
        elif msg.get("state") == "Error":
            say("Highlight names failed: %s" % msg.get("detail", ""))

    def naming_finished(self, err):
        self.hl = None
        if err:
            say("Notes helper said: " + err[-3000:])

    def save_highlights(self, wav, items):
        try:
            marks.write_highlights(wav, items)
            say("Highlights: %s" % ", ".join("%.1f-%.1f" % (h["from"], h["to"]) for h in items))
        except OSError as e:
            say("Could not save the highlights: %s" % e)

    def stop_notes(self):
        """At exit: its stdin closes, so it stops llama-server before it goes."""
        for name in ("an", "hl", "nt"):
            proc = getattr(self, name)
            setattr(self, name, None)   # what it says from now on is ignored
            if proc is not None:
                proc.close_input()
                if not proc.wait(5):
                    proc.kill()
                    proc.wait(3)

    def keep_notes(self, wav, n):
        """A to-do ticked off in the notes."""
        from . import notes
        try:
            notes.write(wav, n)
        except OSError as e:
            say("Could not save the notes: %s" % e)

    def keep_format(self, fmt):
        """Copy notes' arrow picked another format: the next copy, in any transcript, uses it."""
        self.s.notes_format = fmt
        self.s.save()
        for win in self.players.values():
            win.set_notes_format(fmt)

    def index_meaning(self):
        """Readies new transcripts for search by meaning, in the engine (meaning.py)."""
        self.engine.index(self.s.folder)

    # ------------------------------------------------------------ shrinking to M4A
    def in_use(self):
        """Recordings not to touch: being transcribed or waiting for it, or open."""
        used = set(self.queue.waiting) | {w for w, win in self.players.items() if win.isVisible()}
        if self.tx_state == "Working":
            used.add(self.tx_wav)
        used |= set(self.nt_waiting) | ({self.nt_wav} if self.nt is not None else set())
        used |= set(self.hl_waiting) | ({self.hl_wav} if self.hl is not None else set())
        return used

    def shrink_next(self):
        """A transcribed WAV becomes an M4A, about 20 times smaller. One at a time, in a helper at
        low priority; the WAV goes only once the M4A has been checked."""
        if self.shrinking is not None:
            return
        from . import audio
        todo = audio.waiting_to_shrink(Path(self.s.folder), self.in_use() | self.shrink_failed)
        if not todo:
            return
        self.shrink_wav = str(todo[0])
        self.shrink_size = todo[0].stat().st_size
        self.shrinking = proc = child.Child()
        out = []
        proc.line.connect(out.append)
        proc.finished.connect(lambda code, err: proc is self.shrinking and self.shrink_finished(code, err, out))
        proc.start(child.python("localrecorder.audio", "shrink", self.shrink_wav), low_priority=True)

    def shrink_finished(self, code, err, out):
        self.shrinking = None
        out = [x for x in out if x.strip()]
        try:
            msg = json.loads(out[-1]) if out else {}
        except ValueError:
            msg = {}
        wav = self.shrink_wav
        if msg.get("state") != "Done":
            say("Could not shrink %s, kept as WAV: %s %s" % (wav, msg.get("detail", "exit %s" % code), err[-500:]))
            self.shrink_failed.add(wav)
            QTimer.singleShot(1000, self.shrink_next)
            return
        new = msg["path"]
        say("Shrunk to M4A: %s (%d MB to %d MB)" % (new, self.shrink_size // 2**20, Path(new).stat().st_size // 2**20))
        if self.s.latest == wav:
            self.s.latest = new
            self.s.save()
        if self.notice_wav == wav:
            self.notice_wav = new
            self.update_notice()
        win = self.players.pop(wav, None)
        if win is not None:   # opened while the shrink ran: it plays the M4A from now on
            self.players[new] = win
            win.wav = win.player.path = new
        QTimer.singleShot(1000, self.shrink_next)

    def transcribe_next(self):
        if self.tx_state == "Working":
            return
        wav = self.queue.next()
        if wav:
            self.start_transcribe(wav)
        self.save_queue()

    def save_queue(self):
        try:
            self.queue.save(self.tx_wav, self.tx_state == "Working")
        except OSError as e:
            say("Could not save the transcribe line: %s" % e)

    # ------------------------------------------------------------ tray
    def build_menu(self):
        m = self.menu
        m.clear()
        line = states.tray_status(self.tx_state == "Working", self.tx_step, self.tx_percent)
        if line:
            a = m.addAction(line)
            a.triggered.connect(lambda: self.open_notice(self.tx_wav))
            m.addSeparator()
        recording = self.state in ("Recording", "Starting")
        m.addAction("Stop recording" if recording else "Start recording", self.toggle)
        if recording:   # the name is given when it is saved
            m.addAction("Rename recording...", lambda: self.rename(None))
        m.addAction(states.COPY_NOTICE, self.tell_others)   # again, while recording or before a call
        m.addAction("Recordings...", self.open_recordings)
        m.addSeparator()
        m.addAction("Settings", self.settings)
        m.addAction("Help", self.help)
        m.addAction("Exit", self.quit)

    def tray_click(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.state in ("Recording", "Starting", "Saving") or not (self.notice.isVisible() or self.panel.isVisible()):
                self.show_panel()
            elif self.panel.isVisible():
                self.panel.hide()

    def help(self):
        QMessageBox.about(None, TITLE, states.help_html(VERSION, self.keys()))

    def command(self, cmd):
        say("Command: %s" % cmd)
        if cmd == "toggle":
            self.toggle()
        elif cmd == "mark":
            self.mark()
        elif cmd == "show":
            self.show_panel()

    def quit(self):
        if self.state in ("Recording", "Starting", "Saving"):
            say("Exit while recording: save first")
            self.closing = True
            self.stop()
            return
        self.exit_now()

    def exit_now(self):
        self.stop_live()
        self.drop_ready_capture()
        self.stop_notes()
        self.let_models_go()
        for win in list(self.players.values()):
            win.close()     # stops playing
        self.engine.close()   # it ends by itself, indexing or not
        self.qapp.exit(0)   # quit() would ask the windows, and the panel says no

    def copy_report(self):
        """Settings: the end of the log for a bug report, with names, paths and the calls' words taken out."""
        import getpass
        import platform
        try:
            lines = log_path().read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
        except OSError:
            lines = []
        names = [name for _, name in self.engine.speakers + self.engine.mics] + [self.s.speakers_name, self.s.microphone_name]
        head = "%s %s on %s %s, Python %s, Qt %s" % (APP_NAME, VERSION, platform.system(), platform.release(),
                                                    platform.python_version(), QGuiApplication.platformName())
        try:
            user = getpass.getuser()
        except Exception:
            user = ""
        text = log.redact("\n".join([head, ""] + lines), home=str(Path.home()), recordings=self.s.folder,
                          app=str(Path(__file__).resolve().parents[2]), user=user, devices=names)
        QGuiApplication.clipboard().setText(text)

    def uninstall(self):
        """Moves the app, its settings and (if ticked) its models to the Trash, then exits.
        Recordings stay: uninstall.plan keeps any folder that holds them."""
        from . import uninstall
        from .windows import UninstallDialog
        if self.state in ("Recording", "Starting", "Saving"):
            return
        models = uninstall.model_folders(uninstall.hub_cache())
        d = UninstallDialog(states.TRASH, uninstall.size_text(uninstall.folder_size(models)) if models else "", self.s.folder)
        if not d.exec():
            return
        p = uninstall.plan(d.with_models(), self.s.folder)
        say("Uninstall: now %s; after exit %s; kept %s" % (p.now, p.later, p.kept))
        self.stop_transcriber()
        self.stop_notes()
        proc, self.shrinking = self.shrinking, None
        if proc is not None:
            proc.kill()
            proc.wait(3)
        self.engine.close()
        shortcut.unregister_all()
        if sys.platform == "win32":
            from . import appid
            appid.forget()   # the notifications' name and icon
            detect.set_autostart(False)   # no longer started at sign-in
        failed = uninstall.trash(p.now)
        if sys.platform == "win32":
            uninstall.start_after_exit(p.later)
        else:
            failed += uninstall.trash(p.later)   # a file in use can be moved here; no log after this
        left = failed + p.kept
        if left:
            QMessageBox.information(None, TITLE, states.uninstall_left(states.TRASH, [str(x) for x in left]))
        os._exit(0)   # the settings folder is gone: nothing may write it again

    def restart(self):
        say("Restart")
        self.quit()
        if not self.closing:
            subprocess.Popen(launcher_command(), start_new_session=True)


def job_end(line):
    """Done or Error: a helper's job ended (with Keep the AI loaded the helper goes on)."""
    try:
        state = json.loads(line).get("state")
    except (ValueError, AttributeError):
        return ""
    return state if state in ("Done", "Error") else ""


def launcher_command():
    launcher = os.environ.get("LOCALRECORDER_LAUNCHER")
    return [launcher] if launcher else [sys.executable, "-m", "localrecorder"]


def show_in_folder(wav):
    """Opens the folder with the file selected, through the freedesktop file manager interface
    where there is one."""
    if sys.platform == "win32":
        child.detached(["explorer", "/select,", wav])
        return
    try:
        r = subprocess.run(["dbus-send", "--session", "--dest=org.freedesktop.FileManager1", "--type=method_call",
                            "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
                            "array:string:" + QUrl.fromLocalFile(wav).toString(), "string:"], timeout=3)
        if r.returncode == 0:
            return
    except Exception:
        pass
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(wav).parent)))


def tray_icon(kind, percent=-1):
    """idle: a dark red dot; recording: a bright red dot; progress: a ring that fills."""
    pm = QPixmap(64, 64)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if kind == "progress":
        p.setPen(QPen(QColor(128, 128, 128, 160), 8))
        p.drawEllipse(8, 8, 48, 48)
        p.setPen(QPen(QColor(200, 30, 30), 8))
        span = int(360 * 16 * (percent / 100 if percent >= 0 else 0.25))
        p.drawArc(8, 8, 48, 48, 90 * 16, -span)
    else:
        p.setPen(QPen(QColor(255, 255, 255, 200), 3))
        p.setBrush(QColor(230, 30, 30) if kind == "recording" else QColor(150, 30, 30))
        p.drawEllipse(10, 10, 44, 44)
    p.end()
    return QIcon(pm)


def name_app(qapp):
    qapp.setApplicationName("localrecorder")
    # Qt adds " - <display name>" to every title bar unless the title ends with it, so the
    # display name is the whole title: "Local Recorder 0.19.8", not "... - Local Recorder".
    qapp.setApplicationDisplayName(TITLE)
    qapp.setDesktopFileName("localrecorder")


def run(start_recording=False):
    # On Wayland an app may not keep a window on top, place it, or keep it from taking focus.
    # The panel needs all three, so on Linux the app runs through XWayland unless told otherwise.
    if sys.platform.startswith("linux") and os.environ.get("WAYLAND_DISPLAY") and "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    from . import appid
    appid.claim()   # notifications say Local Recorder, not Python
    qapp = QApplication(sys.argv[:1])
    name_app(qapp)
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setWindowIcon(tray_icon("recording"))
    if sys.platform == "win32":
        try:
            from .paths import app_dir
            icon = app_dir() / "icon.png"
            tray_icon("recording").pixmap(64, 64).save(str(icon))
            appid.register(icon)
        except OSError as e:
            say("Notification name not registered: %r" % e)
    app = App(qapp)
    if start_recording:
        QTimer.singleShot(500, app.start)
    return qapp.exec()
