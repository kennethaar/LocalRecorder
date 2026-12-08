"""Helper processes, started and read off the window thread.

On a Windows PC whose virus scanner checks each new process, starting one took 0.5 s on a quiet
PC and over 10 s on a busy one, and QProcess.start() waits for it on the window thread (0.17.7:
the summary opened 10 s after its notification was clicked). Here start() only hands the job
to the launcher, one thread made when the app starts, and returns. What is written before the
process runs is kept and sent once it does; kill() before then means it never runs.

Each helper writes one JSON object per line on stdout; `line` gives each line (decoded, without
its end) on the window thread, and `finished` the exit code and the end of stderr, after the
last line."""
import os
import queue
import subprocess
import sys
import threading

from PySide6.QtCore import QObject, Signal

_jobs = queue.Queue()
_launcher = None
_lock = threading.Lock()


def interpreter():
    """The env's Python. On Windows the env's python.exe is a redirector that starts the base
    Python as a second process: up to 10 s on a scanned PC (the recorder ready 14 s after the
    start, 0.18.0). So the base one is started, told by __PYVENV_LAUNCHER__ which env it runs in,
    as the launcher does for the app (env() below). From base_prefix, not beside the app's own
    program: the app runs from a copy, program/LocalRecorder.exe, with no Python beside it."""
    if sys.platform == "win32" and sys.prefix != sys.base_prefix:
        base = os.path.join(sys.base_prefix, os.path.basename(sys.executable))
        if os.path.exists(base):
            return base
    return sys.executable


def env():
    """The environment for a helper: Python reads __PYVENV_LAUNCHER__ and takes it out of its own.
    PYTHONUTF8: the helper reads stdin and writes stdout and stderr as UTF-8, as write() and
    _read() do. Without it Windows used the code page: "go C:\\Users\\Bjørnar..." arrived as
    BjÃ¸rnar and every recording failed on that PC (2026-12-07)."""
    e = dict(os.environ, PYTHONUTF8="1")
    if interpreter() != sys.executable:
        e["__PYVENV_LAUNCHER__"] = sys.executable
    return e


def python(module, *args):
    """The command line that runs one of the app's modules in a helper."""
    return [interpreter(), "-m", module, *args]


def start_launcher():
    """Made once, at the start, before anything has loaded: a thread made later can wait seconds
    on Windows while another thread loads a library."""
    global _launcher
    with _lock:
        if _launcher is None:
            _launcher = threading.Thread(target=_launch_loop, name="launcher", daemon=True)
            _launcher.start()


def _launch_loop():
    while True:
        job = _jobs.get()
        try:
            job()
        except Exception as e:   # never lose the launcher
            from . import log
            log.write("Launcher: %r" % e, "app")


def _flags():
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def detached(args):
    """A program that runs by itself (Explorer, notify-send): started on the launcher."""
    start_launcher()

    def run():
        try:
            subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=sys.platform != "win32", **_flags())
        except OSError as e:
            from . import log
            log.write("Could not start %s: %s" % (args[0], e), "app")
    _jobs.put(run)


class Child(QObject):
    line = Signal(str)
    finished = Signal(int, str)   # exit code, the end of what it wrote on stderr

    def __init__(self):
        super().__init__()
        self._proc = None
        self._pending = []        # written before it ran
        self._closing = False     # close_input() before it ran
        self._killed = False
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._started = False

    @property
    def running(self):
        """Started (or about to be) and not yet ended."""
        return self._started and not self._done.is_set()

    @property
    def pid(self):
        p = self._proc
        return p.pid if p is not None else None

    def start(self, args, low_priority=False):
        if self._started:
            raise RuntimeError("a Child starts once")
        self._started = True
        start_launcher()
        _jobs.put(lambda: self._spawn(args, low_priority))

    def _spawn(self, args, low_priority):
        with self._lock:
            if self._killed:
                self._end(-1, "")
                return
        flags = _flags()
        if low_priority and sys.platform == "win32":
            flags["creationflags"] = flags.get("creationflags", 0) | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        try:
            proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    env=env(), **flags)
        except OSError as e:
            self._end(-1, str(e))
            return
        err = []
        errs = threading.Thread(target=lambda: err.append(proc.stderr.read()), name="stderr", daemon=True)
        errs.start()
        with self._lock:
            self._proc = proc
            try:
                for data in self._pending:
                    proc.stdin.write(data)
                proc.stdin.flush()
                if self._closing:
                    proc.stdin.close()
            except OSError:
                pass
            self._pending = []
            if self._killed:
                proc.kill()
        threading.Thread(target=self._read, args=(proc, errs, err), name="stdout", daemon=True).start()

    def _read(self, proc, errs, err):
        for raw in proc.stdout:
            self.line.emit(raw.decode("utf-8", "replace").rstrip("\r\n"))
        errs.join()
        code = proc.wait()
        self._end(code, (err[0] if err else b"").decode("utf-8", "replace").strip()[-3000:])

    def _end(self, code, err):
        self._done.set()
        self.finished.emit(code, err)

    def write(self, text):
        data = text.encode("utf-8") if isinstance(text, str) else text
        with self._lock:
            if self._proc is None:
                self._pending.append(data)
                return
            try:
                self._proc.stdin.write(data)
                self._proc.stdin.flush()
            except (OSError, ValueError):
                pass   # it has ended: finished says so

    def close_input(self):
        """Its stdin closes: the helpers take that as stop."""
        with self._lock:
            if self._proc is None:
                self._closing = True
                return
            try:
                self._proc.stdin.close()
            except OSError:
                pass

    def kill(self):
        with self._lock:
            self._killed = True
            if self._proc is not None:
                try:
                    self._proc.kill()
                except OSError:
                    pass

    def wait(self, timeout):
        """True when it has ended. Only at exit: it holds the thread that asks."""
        return self._done.wait(timeout)
