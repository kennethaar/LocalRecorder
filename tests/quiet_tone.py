"""The only sound tests may play on the real speakers: a 22 kHz tone, above human hearing
(children hear up to about 20 kHz), faded in and out over 50 ms so it starts and stops without
an audible click. The speakers' monitor still records it, since it is taken before the speakers."""
import numpy as np

FREQ = 22000


def inaudible_tone(seconds=1.0, rate=48000, amp=0.1):
    t = np.arange(int(seconds * rate)) / rate
    tone = amp * np.sin(2 * np.pi * FREQ * t)
    fade = min(len(t) // 2, int(0.05 * rate))
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, fade))
    tone[:fade] *= ramp
    tone[-fade:] *= ramp[::-1]
    return np.stack([tone, tone], axis=1).astype(np.float32)
