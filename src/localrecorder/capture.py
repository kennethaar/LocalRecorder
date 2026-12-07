"""The capture helper: records Others (every speaker, or the chosen one) on the left channel and
Me (the microphone) on the right, into one stereo .partial.wav. In a call (--app), Others is only
what the call app plays, where that can be done (callaudio.py); else the speakers.

Runs as its own process, so a busy or stuck window never stalls the audio:

    python -m localrecorder.capture <out.partial.wav> [--mic ID] [--speakers ID] [--only-me] [--app NAME]
    python -m localrecorder.capture --ready         started with the app: loads, then waits

Started with the app (--ready), it loads and waits, opening nothing. When the panel asks first,
"open {"mic": ID, "speakers": ID, "only_me": bool, "app": NAME}" opens the devices, and what
they hear is thrown away: "go <out.partial.wav>" keeps all from that instant on, so a recording
starts the moment the user says they agreed. "go" without "open" opens them then. Any other
line or EOF ends it without writing a file.

It reports one JSON object per line on stdout:

    {"state": "Recording", "detail": "<mic> / <speakers>", "others": "<app>" or ""}
    {"levels": [others, me]}                       every 50 ms, 0-100
    {"state": "Saved"|"Incomplete", "path": ..., "note": ..., "full": bool}
    {"state": "Error", "detail": ...}

A line "stop" on stdin stops it. So does stdin closing: if the app dies, the recording is saved
as incomplete instead of being lost.

Each device runs on its own clock. Output is paced by the PC's clock, 0.3 s behind, so silence
stays in the file (a speaker that plays nothing delivers nothing). A device that runs ahead loses
up to 1 % of its oldest audio per read until less than a second waits; one that is behind is
padded with silence. A device that drops out leaves the others recording; a microphone that drops
out is replaced by the default one.
"""
import argparse
import collections
import json
import sys
import threading
import time

import numpy as np

from . import callaudio, devices, log, naming, wav

BLOCK = 480            # 10 ms at 48 kHz: what each device read delivers
STEP = 4800            # the most frames written at once
LATENCY = 0.30         # seconds the output runs behind the clock
TARGET = wav.RATE      # frames a device may run ahead before it is trimmed
MAX_BUFFER = 60 * wav.RATE


def emit(**kw):
    sys.stdout.write(json.dumps(kw) + "\n")
    sys.stdout.flush()


def say(text):
    log.write(text, "capture")


class Feed:
    """What one device delivered and has not been written yet."""

    def __init__(self, name, device):
        self.name = name
        self.device = device
        self.chunks = collections.deque()
        self.buffered = 0
        self.lock = threading.Lock()
        self.peak = 0.0
        self.gone = False
        self.started = threading.Event()
        self.running = True
        self.dropped = self.lost = 0
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        try:
            with self.device.recorder(samplerate=wav.RATE, channels=2, blocksize=BLOCK) as r:
                self.started.set()
                while self.running:
                    data = r.record(numframes=BLOCK)
                    if data.size == 0:
                        continue
                    mono = data.mean(axis=1, dtype=np.float32) if data.ndim == 2 else data.astype(np.float32)
                    self.add(mono)
        except Exception as e:
            if self.running:
                say("%s stopped: %r" % (self.name, e))
            self.gone = True
            self.started.set()

    def add(self, mono):
        with self.lock:
            room = MAX_BUFFER - self.buffered
            if room <= 0:
                self.lost += len(mono)
                return
            if len(mono) > room:
                self.lost += len(mono) - room
                mono = mono[:room]
            self.chunks.append(mono)
            self.buffered += len(mono)
            p = float(np.max(np.abs(mono))) if len(mono) else 0.0
            if p > self.peak:
                self.peak = p

    def take_peak(self):
        with self.lock:
            p, self.peak = self.peak, 0.0
        return p

    def _pop(self, n):
        out = np.zeros(n, np.float32)
        got = 0
        while got < n and self.chunks:
            c = self.chunks[0]
            k = min(n - got, len(c))
            out[got:got + k] = c[:k]
            got += k
            if k == len(c):
                self.chunks.popleft()
            else:
                self.chunks[0] = c[k:]
        self.buffered -= got
        return out

    def read(self, n):
        """n frames; silence for what has not arrived."""
        with self.lock:
            extra = self.buffered - n - TARGET
            if extra > 0:
                skip = min(extra, max(1, n // 100))
                self._pop(skip)
                self.dropped += skip
            return self._pop(n)

    def note(self):
        parts = []
        if self.dropped >= 0.05 * wav.RATE:
            parts.append("left out %.1f s of %s to keep it in step with the PC clock" % (self.dropped / wav.RATE, self.name))
        if self.lost >= 0.05 * wav.RATE:
            parts.append("lost %.1f s of %s while the PC was too busy" % (self.lost / wav.RATE, self.name))
        return "; ".join(parts)

    def drop(self):
        """Forgets what came before: heard while asking, before anyone agreed."""
        with self.lock:
            self.chunks.clear()
            self.buffered = 0
            self.peak = 0.0
            self.dropped = self.lost = 0

    def close(self):
        self.running = False
        self.thread.join(0.5)   # a silent Windows loopback may never return; it is a daemon


def to_pcm(left, right):
    pair = np.empty((len(left), 2), np.float32)
    pair[:, 0] = left
    pair[:, 1] = right
    np.clip(pair, -1.0, 1.0, out=pair)
    return (pair * 32767).astype("<i2").tobytes()


def watch_stdin(stop: threading.Event, why: list):
    for line in sys.stdin:
        if line.strip() == "stop":
            stop.set()
            return
    why.append("The app closed; the audio so far is kept.")
    stop.set()


def read_go():
    """The path from "go <path>" on stdin; None for anything else, or EOF."""
    line = sys.stdin.readline().strip()
    return line[3:].strip() if line.startswith("go ") else None


def run(out, mic_id="", speakers_id="", only_me=False, max_seconds=wav.MAX_SECONDS, app="", wait_go=None):
    """wait_go: started ahead; opens the devices, then asks it for the path (read_go)."""
    stop = threading.Event()
    why = []      # why it stopped early, when it did
    if wait_go is None:
        threading.Thread(target=watch_stdin, args=(stop, why), daemon=True).start()
    mic = None
    outs = []
    writer = None
    full = False
    try:
        try:
            mdev, mic, outs, only_app = _open(mic_id, speakers_id, only_me, app)
        except Exception as e:
            if wait_go is None:
                raise
            mdev, failed = None, e   # said once told to go: nothing to say if they said no
        if wait_go is not None:
            out = wait_go()
            if not out:
                for f in ([mic] if mic else []) + outs:
                    f.drop()
                return 0
            for f in ([mic] if mic else []) + outs:
                f.drop()   # from this instant on
            threading.Thread(target=watch_stdin, args=(stop, why), daemon=True).start()
            if mdev is None:
                raise failed
        writer = wav.Writer(out)
        names = "only me" if only_me else ", ".join(f.name for f in outs if not f.gone)
        emit(state="Recording", detail="%s / %s" % (mdev.name, names), others=only_app)
        say("Recording: %s / %s" % (mdev.name, names))
        start = time.monotonic()
        frames = 0
        last_check = last_level = 0.0
        mic_lost_at = None
        mic_gone_id = ""
        last_try = 0.0
        logged_gone = set()
        last_scan = 0.0
        scans = _Found()
        while not stop.is_set():
            now = time.monotonic() - start
            # The microphone dropped out: Me is silent until another one takes over.
            if mic is not None and mic.gone:
                say("Microphone %s dropped out" % mic.name)
                mic_gone_id = str(mic.device.id)
                mic.close()
                mic = None
                mic_lost_at = now
            if mic is None and now - last_try >= 0.5:
                last_try = now
                d = devices.microphone("", mic_gone_id)
                if d is not None:
                    mic = Feed("microphone " + d.name, d)
                    emit(state="Recording", detail="%s / %s" % (d.name, names), others=only_app)
                elif now - mic_lost_at >= 30:
                    raise RuntimeError("The microphone disconnected.")
            for f in outs:
                if f.gone and f.name not in logged_gone:
                    logged_gone.add(f.name)
                    say("%s stopped; recording goes on from the others" % f.name)
            if only_app:
                # The call app's streams come and go (Linux): new ones join; when it plays
                # nothing at all, Others is silence, not an error.
                if now - last_scan >= 2.0:
                    last_scan = now
                    _scan(only_app, outs, scans)
                for d in scans.take():
                    outs.append(Feed(d.name, d))
            elif outs and all(f.gone for f in outs):
                raise RuntimeError("An audio device disconnected.")
            if writer.seconds >= max_seconds:
                say("Five hours, the most one file holds: this part ends here")
                full = True
                break
            if now - last_level >= 0.05:
                others = max((f.take_peak() for f in outs), default=0.0)
                me = mic.take_peak() if mic else 0.0
                emit(levels=[devices.level(others), devices.level(me)])
                last_level = now
            target = int(max(0.0, now - LATENCY) * wav.RATE)
            n = min(STEP, target - frames)
            if n <= 0:
                time.sleep(0.01)
                continue
            frames += write_frames(writer, outs, mic, n)
            if now - last_check >= 1.0:
                writer.checkpoint()
                last_check = now
        # Drain what was captured up to now, so the last 0.3 s is kept.
        remaining = int((time.monotonic() - start) * wav.RATE) - frames
        if full:
            remaining = 0
        while remaining > 0:
            n = min(STEP, remaining)
            write_frames(writer, outs, mic, n)
            remaining -= n
    except Exception as e:
        why.append(str(e) or e.__class__.__name__)
    finally:
        for f in ([mic] if mic else []) + outs:
            note = f.note()
            if note:
                say("Kept recording: " + note)
            f.close()
    return finish(writer, out, why, full)


def _open(mic_id, speakers_id, only_me, app):
    """The microphone and the speakers (or the call app), started: (mic device, mic feed,
    others' feeds, the call app when Others is only it)."""
    outs, mic = [], None
    try:
        mdev = devices.microphone(mic_id)
        if mdev is None:
            raise RuntimeError("No microphone is on. Turn one on and try again.")
        if mic_id and str(mdev.id) != mic_id:
            say("The chosen microphone is not connected, so %s records you" % mdev.name)
        mic = Feed("microphone " + mdev.name, mdev)
        only_app = ""   # the call app, when Others is only what it plays
        if only_me:
            say("Only me: the speakers are not recorded")
        elif app:
            outs = _call_feeds(app)
            if outs:
                only_app = app
            else:
                say("Cannot record only %s here: recording the speakers" % app)
        if not only_me and not outs:
            spk, note = devices.outputs(speakers_id)
            if note:
                say(note)
            for s in spk:
                try:
                    outs.append(Feed(s.name, devices.loopback(s)))
                except Exception as e:
                    say("Cannot record from %s: %r" % (s.name, e))
            if not outs:
                raise RuntimeError("No speaker or headset is on. Turn one on and try again.")
        for f in [mic] + outs:
            f.started.wait(5)
        if mic.gone:
            raise RuntimeError("The microphone did not start.")
        if outs and all(f.gone for f in outs):
            raise RuntimeError("The speakers did not start.")
        return mdev, mic, outs, only_app
    except Exception:
        for f in ([mic] if mic else []) + outs:   # opened, then another failed
            f.close()
        raise


def _call_feeds(app):
    """Feeds that hear only app, all started; [] when none could start."""
    feeds = []
    for d in callaudio.targets(app):
        try:
            feeds.append(Feed(d.name, d))
        except Exception as e:
            say("Cannot record %s: %r" % (d.name, e))
    for f in feeds:
        f.started.wait(5)
    live = [f for f in feeds if not f.gone]
    for f in feeds:
        if f.gone:
            f.close()
    if live:
        say("Others is only %s: %s" % (app, ", ".join(f.name for f in live)))
    return live


class _Found:
    """Streams found by the background scan, handed to the writing loop."""

    def __init__(self):
        self.lock = threading.Lock()
        self.items = []
        self.busy = False

    def take(self):
        with self.lock:
            out, self.items = self.items, []
        return out


def _scan(app, outs, found):
    """Looks for the app's new streams in the background: pactl must not stall the writing."""
    if found.busy:
        return
    known = {f.device.id for f in outs}
    found.busy = True

    def look():
        try:
            new = callaudio.new_streams(app, known)
            if new:
                say("New stream of %s: %s" % (app, ", ".join(d.name for d in new)))
            with found.lock:
                found.items.extend(new)
        finally:
            found.busy = False
    threading.Thread(target=look, daemon=True).start()


def write_frames(writer, outs, mic, n):
    left = np.zeros(n, np.float32)
    for f in outs:
        left += f.read(n)   # every speaker is read every time, so all keep the same pace
    right = mic.read(n) if mic else np.zeros(n, np.float32)
    writer.write(to_pcm(left, right))
    return n


def finish(writer, out, why, full):
    early = why[0] if why else ""
    if writer is None or writer.bytes == 0:
        if writer is not None:
            writer.close()
            try:
                writer.path.unlink()
            except OSError:
                pass
        emit(state="Error", detail=early or "No audio saved.")
        say("Error: " + (early or "No audio saved."))
        return 1
    try:
        writer.close()
        channels, data = wav.check(writer.path)
        if channels != 2 or data != writer.bytes:
            raise ValueError("WAV validation failed.")
        kind = "Incomplete" if early else "Saved"
        final = naming.final_path(writer.path, kind)
        writer.path.rename(final)
        emit(state=kind, path=str(final), note=early, full=full)
        say("%s after %.0f s: %s%s" % (kind, writer.seconds, final, (" (" + early + ")") if early else ""))
        return 0
    except Exception as e:
        emit(state="Error", detail="The audio is kept at %s | %s" % (out, e))
        say("Error finishing %s: %r" % (out, e))
        return 1


def main(argv=None):
    p = argparse.ArgumentParser(prog="localrecorder.capture")
    p.add_argument("out", nargs="?", default="")
    p.add_argument("--ready", action="store_true",
                   help="started ahead: load, then wait for 'go <out>' on stdin; anything else ends it")
    p.add_argument("--mic", default="")
    p.add_argument("--speakers", default="")
    p.add_argument("--only-me", action="store_true")
    p.add_argument("--max-seconds", type=float, default=wav.MAX_SECONDS)
    p.add_argument("--app", default="", help="the call app, as call detection names it")
    a = p.parse_args(argv)
    if a.ready:
        # Started with the app: the slow part (numpy, the sound library) is done long before
        # anyone agrees (2026-12-05). Nothing is opened until "open", nothing written before "go".
        t = time.monotonic()
        try:
            devices._sc()
        except Exception:
            pass   # run() says what is wrong, once told to go
        say("Loaded in %.1f s, ready to record" % (time.monotonic() - t))
        line = sys.stdin.readline().strip()
        if line.startswith("go "):
            return run(line[3:].strip(), a.mic, a.speakers, a.only_me, a.max_seconds, a.app)
        if not line.startswith("open "):
            return 0
        o = json.loads(line[5:])
        return run("", o.get("mic", ""), o.get("speakers", ""), bool(o.get("only_me")), a.max_seconds,
                   o.get("app", ""), wait_go=read_go)
    if not a.out:
        p.error("the recording's path is needed")
    return run(a.out,a.mic, a.speakers, a.only_me, a.max_seconds, a.app)


if __name__ == "__main__":
    log.utf8_stdio()
    sys.exit(main())
