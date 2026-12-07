"""The engine: one helper process, started with the app, that does what needs the heavy
libraries, so the window process never loads them (DESIGN.md section 25):

- playing a recording (SoundCard, numpy, PyAV: player.py),
- search by meaning (onnxruntime, tokenizers: meaning.py),
- listing the sound devices and the test bars in Settings (SoundCard: devices.py),
- the weekly update check (OpenSSL: update.py).

On Windows a library being loaded holds a lock every new thread and window in that process waits
for, and a virus scanner can make one load take seconds: in the window process that froze the
windows (0.17.7). Loaded here, it holds nothing but the engine.

It reads one JSON object per line on stdin and writes one per line on stdout:

    in:  {"do": "play", "player": K, "seq": N, "path": P, "at": S or null}
         {"do": "pause" | "close", "player": K, "seq": N}
         {"do": "seek", "player": K, "seq": N, "at": S}
         {"do": "index", "folder": F}
         {"do": "similar", "ask": N, "folder": F, "query": Q, "exact": {wav: [line, ...]}}
         {"do": "devices"}
         {"do": "meter", "kind": "mic" | "speaker", "device": ID}   {"do": "meters_off"}
         {"do": "update", "current": VERSION}
    out: {"player": K, "seq": N, "at": S, "playing": bool, "error": str}   while it plays, and once when it stops
         {"closed": K}                                                    the file is let go
         {"similar": N, "found": [{"wav": P, "lines": [[i, start, end, speaker, text], ...]}]}
         {"devices": {"speakers": [[id, name]], "mics": [[id, name]]}}
         {"level": "mic" | "speaker", "value": 0-100}
         {"update": VERSION or ""}

EOF on stdin ends it. The window side (EngineClient, RemotePlayer, EngineMeter) is below; this
module loads nothing heavy until the engine runs."""
import json
import queue
import sys
import threading
import time

REPORT_SECONDS = 0.1


def say_log(text):
    from . import log
    log.write(text, "engine")


# ------------------------------------------------------------------ the engine process
class Engine:
    def __init__(self, say, output=None):
        self.say = say
        self.output = output        # rate -> speakers; None: the real ones
        self.players = {}           # key -> [Player, seq]
        self.told = {}              # key -> what was last said about it
        self.meters = {}            # kind -> devices.Meter
        self.slow = queue.Queue()   # search by meaning: one at a time, on its own thread
        threading.Thread(target=self._slow_loop, name="meaning", daemon=True).start()

    def handle(self, m):
        do = m.get("do")
        if do in ("play", "pause", "seek", "close"):
            self._player(do, m)
        elif do == "index":
            self.slow.put(lambda: self._index(m["folder"]))
        elif do == "similar":
            self.slow.put(lambda: self._similar(m))
        elif do == "devices":
            from . import devices
            self.say({"devices": {"speakers": [[d.id, d.name] for d in devices.speakers()],
                                  "mics": [[d.id, d.name] for d in devices.microphones()]}})
        elif do == "meter":
            from . import devices
            old = self.meters.pop(m["kind"], None)
            if old is not None:
                old.close()
            self.meters[m["kind"]] = devices.Meter(m["kind"], m.get("device", ""))
        elif do == "meters_off":
            for meter in self.meters.values():
                meter.close()
            self.meters = {}
        elif do == "update":
            from . import update
            threading.Thread(target=lambda: self.say({"update": update.check(current=m.get("current", ""))}),
                             daemon=True).start()

    def _player(self, do, m):
        from .player import Player
        k = m["player"]
        entry = self.players.get(k)
        if do == "close":
            if entry is not None:
                entry[0].let_go()
                self.players.pop(k, None)
                self.told.pop(k, None)
            self.say({"closed": k})
            return
        if do == "play" and (entry is None or entry[0].path != m["path"]):
            if entry is not None:
                entry[0].let_go()
            p = Player(m["path"])
            if self.output is not None:
                p.output = lambda p=p: self.output(p.rate)
            entry = self.players[k] = [p, 0]
        if entry is None:
            return
        p = entry[0]
        entry[1] = m.get("seq", entry[1])
        if do == "play":
            p.play(m.get("at"))
        elif do == "pause":
            p.pause()
        elif do == "seek":
            p.seek(m["at"])
        self.told.pop(k, None)   # said at the next report, whatever it is
        self.report()

    def report(self):
        """Where each player is: every turn while it plays, once when it stops; and the levels."""
        for k, (p, seq) in list(self.players.items()):
            now = (seq, p.playing, round(p.position, 2), p.error)
            if p.playing or self.told.get(k) != now:
                self.told[k] = now
                self.say({"player": k, "seq": seq, "at": round(p.position, 3), "playing": p.playing, "error": p.error})
        for kind, meter in list(self.meters.items()):
            self.say({"level": kind, "value": meter.take()})

    def _slow_loop(self):
        while True:
            job = self.slow.get()
            try:
                job()
            except Exception as e:
                say_log("Search by meaning not available: %r" % e)

    def _index(self, folder):
        from . import meaning
        try:
            done = meaning.index_folder(folder)
            if done:
                say_log("Ready for search by meaning: %d transcript(s)" % done)
        except meaning.Stopped:
            pass

    def _similar(self, m):
        from . import meaning
        found = []
        try:
            exact = {_path(w): set(lines) for w, lines in m.get("exact", {}).items()}
            meaning.index_folder(m["folder"])
            found = meaning.similar(meaning.shared_model(), m["folder"], m["query"], exact)
        except Exception as e:   # offline the first time, or no model: exact only
            say_log("Search by meaning not available: %r" % e)
        self.say({"similar": m["ask"], "found": [
            {"wav": str(h.wav), "lines": [[i, s.start, s.end, s.speaker, s.text] for i, s in h.lines]} for h in found]})

    def stop(self):
        for meter in self.meters.values():
            meter.close()
        for p, _ in self.players.values():
            p.pause()


def _path(p):
    from pathlib import Path
    return Path(p)


def main():
    out = sys.stdout.buffer
    lock = threading.Lock()

    def say(msg):
        data = (json.dumps(msg) + "\n").encode("utf-8")
        with lock:
            try:
                out.write(data)
                out.flush()
            except (OSError, ValueError):
                pass
    t = time.monotonic()
    import numpy  # noqa: F401   the slow part, done at once: the first click then waits for nothing
    from . import audio, devices, player  # noqa: F401
    try:
        devices._sc()
    except Exception:
        pass
    say_log("Loaded in %.1f s" % (time.monotonic() - t))
    engine = Engine(say)

    def reporter():
        while True:
            time.sleep(REPORT_SECONDS)
            try:
                engine.report()
            except Exception as e:
                say_log("Report: %r" % e)
    threading.Thread(target=reporter, name="reporter", daemon=True).start()
    for raw in sys.stdin.buffer:
        try:
            engine.handle(json.loads(raw))
        except Exception as e:
            say_log("Could not do %s: %r" % (raw[:200], e))
    engine.stop()
    from . import meaning
    meaning.stop()
    import os
    os._exit(0)   # the app has gone: nothing here is worth waiting for


# ------------------------------------------------------------------ the window side
class RemotePlayer:
    """The transcript window's player, played by the engine. It answers at once from what it was
    told to do; the engine's reports set it right. seq: a report about an earlier command is
    old news (a pause must not look like play again)."""

    def __init__(self, path, key, send, duration=None):
        self.path, self.key, self.send = str(path), key, send
        if duration is None:
            from . import audio
            rate, frames = audio.length(self.path)   # the header only: the window opens at once
            duration = frames / rate
        self.duration = duration
        self.seq = 0
        self.error = ""
        self._playing = False
        self._at, self._since = 0.0, time.monotonic()

    @property
    def playing(self):
        return self._playing   # until the engine says it stopped

    @property
    def position(self):
        if not self._playing:
            return self._at
        return min(self.duration, self._at + time.monotonic() - self._since)

    def _tell(self, do, **kw):
        self.seq += 1
        self.send(dict({"do": do, "player": self.key, "seq": self.seq}, **kw))

    def _set(self, at, playing):
        self._at, self._since, self._playing = max(0.0, min(at, self.duration)), time.monotonic(), playing

    def play(self, seconds=None):
        at = self.position if seconds is None else seconds
        if at >= self.duration:
            at = 0.0
        self._set(at, True)
        self.error = ""
        self._tell("play", path=self.path, at=at)

    def seek(self, seconds):
        self._set(seconds, self._playing)
        self._tell("seek", at=seconds)

    def pause(self):
        if self._playing:
            self._set(self.position, False)
            self._tell("pause")

    def let_go(self, then=None):
        """Stops and closes the file (Windows will not rename an open file); then() once it is."""
        self._set(self.position, False)
        self._tell("close")
        self.then = then

    def heard(self, m):
        if m.get("seq", 0) < self.seq:
            return   # about an earlier command
        if "closed" in m:
            then, self.then = getattr(self, "then", None), None
            if then:
                then()
            return
        self._set(float(m["at"]), bool(m["playing"]))
        self.error = m.get("error", "")


class EngineMeter:
    """A Settings test bar: the engine measures, this keeps the loudest since the last look."""

    def __init__(self, client, kind, device):
        self.client, self.kind = client, kind
        client.levels[kind] = 0
        client.send({"do": "meter", "kind": kind, "device": device})

    def take(self):
        v = self.client.levels.get(self.kind, 0)
        self.client.levels[self.kind] = 0
        return v

    def close(self):
        self.client.levels.pop(self.kind, None)
        if not self.client.levels:
            self.client.send({"do": "meters_off"})


def _qt_client():
    from PySide6.QtCore import QObject, Signal
    from . import child

    class EngineClient(QObject):
        """The app's end of the engine: started with the app, started again if it ends."""
        devices_changed = Signal()
        update_found = Signal(str)

        def __init__(self):
            super().__init__()
            self.proc = None
            self.players = {}           # key -> RemotePlayer
            self.next_key = 0
            self.asks, self.next_ask = {}, 0
            self.levels = {}
            self.speakers, self.mics = [], []   # (id, name), from the engine
            self.closing = False
            self.start()

        def start(self):
            self.proc = child.Child()
            self.proc.line.connect(self._line)
            self.proc.finished.connect(self._ended)
            self.proc.start(child.python("localrecorder.engine"))
            self.send({"do": "devices"})

        def _ended(self, code, err):
            if self.closing:
                return
            say_log("The engine ended (exit %s)%s" % (code, ": " + err if err else ""))
            self.proc = None
            for p in self.players.values():
                p._set(p.position, False)
                p.seq += 1   # what it said before it ended is old news

        def send(self, m):
            if self.closing:
                return
            if self.proc is None:
                self.start()   # it ended: once more, with what is asked now
            self.proc.write(json.dumps(m) + "\n")

        def _line(self, text):
            try:
                m = json.loads(text)
            except ValueError:
                return
            if "player" in m or "closed" in m:
                p = self.players.get(m.get("player", m.get("closed")))
                if p is not None:
                    p.heard(dict(m, seq=m.get("seq", p.seq)) if "closed" in m else m)
            elif "level" in m:
                if m["level"] in self.levels:
                    self.levels[m["level"]] = max(self.levels[m["level"]], m["value"])
            elif "similar" in m:
                done = self.asks.pop(m["similar"], None)
                if done is not None:
                    done(_hits(m["found"]))
            elif "devices" in m:
                d = m["devices"]
                self.speakers = [tuple(x) for x in d.get("speakers", [])]
                self.mics = [tuple(x) for x in d.get("mics", [])]
                self.devices_changed.emit()
            elif "update" in m:
                self.update_found.emit(m["update"] or "")

        def player(self, path):
            self.next_key += 1
            p = self.players[self.next_key] = RemotePlayer(path, self.next_key, self.send)
            return p

        def drop(self, p):
            """The window closed: the engine lets the file go, and forgets it."""
            p.let_go(lambda: self.players.pop(p.key, None))

        def similar(self, folder, query, exact, done):
            """Lines that may be about query: done(hits) on the window thread, if it ever comes."""
            self.next_ask += 1
            self.asks = {self.next_ask: done}   # only the latest ask counts
            self.send({"do": "similar", "ask": self.next_ask, "folder": str(folder), "query": query,
                       "exact": {str(w): sorted(lines) for w, lines in exact.items()}})

        def index(self, folder):
            self.send({"do": "index", "folder": str(folder)})

        def refresh_devices(self):
            self.send({"do": "devices"})

        def meter(self, kind, device):
            return EngineMeter(self, kind, device)

        def check_update(self, current):
            self.send({"do": "update", "current": current})

        def close(self):
            """At exit: its stdin closes and it ends by itself."""
            if self.proc is not None:
                self.proc.close_input()
            self.closing = True

    return EngineClient


def _hits(found):
    from pathlib import Path
    from .transcript import MeetingHits, Segment
    return [MeetingHits(Path(h["wav"]), [(i, Segment(a, b, who, text)) for i, a, b, who, text in h["lines"]])
            for h in found]


def client():
    """The engine, started; for the app."""
    return _qt_client()()


if __name__ == "__main__":
    from . import log
    log.utf8_stdio()
    main()
