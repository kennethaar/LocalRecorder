"""Microphones and speakers, through SoundCard: WASAPI on Windows, PulseAudio (PipeWire's pulse
server) on Linux. The same code records the speakers on both: a speaker's loopback is a
microphone that hears what it plays."""
import sys
import threading
from dataclasses import dataclass

import numpy as np


@dataclass
class Device:
    id: str
    name: str


def _sc():
    import soundcard
    return soundcard


def microphones() -> list[Device]:
    try:
        return [Device(str(m.id), m.name) for m in _sc().all_microphones(include_loopback=False)]
    except Exception:
        return []


def speakers() -> list[Device]:
    try:
        return [Device(str(s.id), s.name) for s in _sc().all_speakers()]
    except Exception:
        return []


def default_microphone():
    return _sc().default_microphone()


def microphone(device_id: str = "", not_id: str = ""):
    """The chosen microphone, else the system default, else any other one. None when there is
    none. not_id is one that just dropped out, which the system may still name as default."""
    sc = _sc()
    if device_id:
        for m in sc.all_microphones(include_loopback=False):
            if str(m.id) == device_id and str(m.id) != not_id:
                return m
    try:
        m = sc.default_microphone()
        if str(m.id) != not_id:
            return m
    except Exception:
        pass
    for m in sc.all_microphones(include_loopback=False):
        if str(m.id) != not_id:
            return m
    return None


def loopback(speaker):
    """The loopback microphone that hears what speaker plays."""
    sc = _sc()
    ids = [str(speaker.id) + ".monitor", str(speaker.id)] if sys.platform.startswith("linux") else [str(speaker.id)]
    for mid in ids:
        try:
            return sc.get_microphone(id=mid, include_loopback=True)
        except Exception:
            pass
    return sc.get_microphone(id=speaker.name, include_loopback=True)


def outputs(chosen: str = ""):
    """(speakers to record, note). The chosen one, or every speaker and headset that is on when
    none is chosen or it is not connected."""
    sc = _sc()
    active = list(sc.all_speakers())
    picked = [s for s in active if str(s.id) == chosen] if chosen else []
    note = ""
    if chosen and not picked:
        note = "The chosen speakers are not connected, so every speaker is recorded"
    return (picked or active), note


def level(peak: float) -> int:
    """0-100 over -60..0 dB, so speech fills most of a bar and room noise stays near 0."""
    if peak <= 0.001:
        return 0
    return int(max(0, min(100, round((20 * np.log10(peak) + 60) / 60 * 100))))


class Meter:
    """A live level for one device, for the test bars in Settings. kind is "mic" or "speaker"."""

    def __init__(self, kind: str, device_id: str):
        self.peak = 0.0
        self.running = True
        self.error = ""
        self.thread = threading.Thread(target=self._run, args=(kind, device_id), daemon=True)
        self.thread.start()

    def _run(self, kind, device_id):
        try:
            if kind == "mic":
                dev = microphone(device_id)
            else:
                outs, _ = outputs(device_id)
                dev = loopback(outs[0]) if outs else None
            if dev is None:
                self.error = "Nothing to test"
                return
            with dev.recorder(samplerate=48000, channels=2, blocksize=960) as r:
                while self.running:
                    data = r.record(numframes=960)
                    p = float(np.max(np.abs(data))) if data.size else 0.0
                    self.peak = max(self.peak, p)
        except Exception as e:
            self.error = str(e)

    def take(self) -> int:
        p, self.peak = self.peak, 0.0
        return level(p)

    def close(self):
        """Waits for the device to close: a stream left open when the app exits makes
        PulseAudio abort the process."""
        self.running = False
        self.thread.join(1.0)
