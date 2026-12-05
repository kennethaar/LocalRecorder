"""Logs each time the window thread was busy too long to answer a click, and where it was:
the log (and Copy report) then says what to move off the window thread next, measured on the
PC where it happened. The window thread calls beat() from a timer; this thread watches."""
import os
import sys
import threading
import time
import traceback


class Watchdog:
    def __init__(self, write, limit=0.25, poll=0.05):
        self.write, self.limit, self.poll = write, limit, poll
        self.main = threading.main_thread().ident
        self.last = time.monotonic()
        self.where = None      # the window thread's stack when it was first seen busy
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._watch, name="watchdog", daemon=True).start()

    def stop(self):
        self._stop.set()

    def beat(self):
        now = time.monotonic()
        where, self.where = self.where, None
        if where is not None:
            self.write("Window thread busy %.1f s in %s" % (now - self.last, where))
        self.last = now

    def _watch(self):
        while not self._stop.wait(self.poll):
            if self.where is None and time.monotonic() - self.last > self.limit:
                frame = sys._current_frames().get(self.main)
                if frame is not None:
                    self.where = _short(traceback.extract_stack(frame))


_HERE = os.path.dirname(os.path.abspath(__file__))


def _short(stack):
    """Up to four frames, innermost last: ending one past the app's own innermost frame, so the
    library call it waited on shows; or simply the innermost four."""
    ours = [i for i, f in enumerate(stack) if os.path.dirname(os.path.abspath(f.filename)) == _HERE]
    end = ours[-1] + 2 if ours else len(stack)
    return " > ".join("%s:%d %s" % (os.path.basename(f.filename), f.lineno, f.name) for f in stack[max(0, end - 4): end])
