"""Work that could hold the windows (reading every transcript, asking the sound system) runs
here, on its own thread; the result comes back on the window thread. The window thread only
draws and reacts, so a click is always answered."""
import threading

from PySide6.QtCore import QObject, Signal


class Latest(QObject):
    """One job at a time on one thread. Asked again while a job runs or waits, only the latest
    ask's result is delivered: typing on makes earlier searches moot."""
    _ready = Signal(int, object)

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.name = name
        self._cv = threading.Condition()
        self._job = None
        self._asked = self._delivered = 0
        self._thread = None
        self._ready.connect(self._deliver)

    @property
    def busy(self):
        """A result not yet handed back."""
        return self._delivered != self._asked

    def run(self, fn, on_done):
        """fn() on the thread, then on_done(result) on the window thread. If fn raises, it is
        logged and on_done is not called."""
        with self._cv:
            self._asked += 1
            self._job = (self._asked, fn, on_done)
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, name=self.name, daemon=True)
                self._thread.start()
            self._cv.notify()

    def _loop(self):
        while True:
            with self._cv:
                while self._job is None:
                    self._cv.wait()
                n, fn, on_done = self._job
                self._job = None
            try:
                out = (on_done, fn(), None)
            except Exception as e:
                out = (on_done, None, e)
            self._ready.emit(n, out)

    def _deliver(self, n, out):
        on_done, result, error = out
        if n != self._asked:
            return   # asked again since: the next result is the one that counts
        self._delivered = n
        if error is not None:
            from . import log
            log.write("%s failed: %r" % (self.name, error), "app")
            return
        on_done(result)
