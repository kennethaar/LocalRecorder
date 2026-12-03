"""Makes a short test call with Piper: Others (one voice) on the left, Me (another voice) on the
right, plus a quiet copy of Others in Me, as a microphone hears speakers.

    python tests/make_call_wav.py <out.wav> <piper binary> <voices folder>
"""
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 48000

LINES = [  # (seconds, speaker, voice, text)
    (1.0, "Others", "en_US-lessac-medium", "Hi, thanks for joining. Can you send the budget report by Friday?"),
    (7.0, "Me", "en_GB-jenny_dioco-medium", "Yes, I will send the budget report on Thursday morning."),
    (13.0, "Others", "en_US-lessac-medium", "Great. Then we can review it together next week."),
    (19.0, "Me", "en_GB-jenny_dioco-medium", "Sounds good. I will book a meeting room for Tuesday."),
]


def speak(piper, voices, voice, text, tmp):
    out = tmp / ("%s.wav" % abs(hash((voice, text))))
    subprocess.run([piper, "--model", str(Path(voices) / (voice + ".onnx")), "--output_file", str(out)],
                   input=text.encode(), check=True, capture_output=True)
    with wave.open(str(out)) as w:
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
    idx = np.arange(0, len(x), rate / RATE)   # to 48 kHz, linear: good enough for speech
    return np.interp(idx, np.arange(len(x)), x).astype(np.float32)


def main(out, piper, voices):
    tmp = Path(out).parent
    left = np.zeros(RATE * 26, np.float32)
    right = np.zeros_like(left)
    for at, speaker, voice, text in LINES:
        s = speak(piper, voices, voice, text, tmp)[: len(left) - int(at * RATE)]
        i = int(at * RATE)
        if speaker == "Others":
            left[i:i + len(s)] += s
            right[i:i + len(s)] += 0.3 * s     # the microphone hears the speakers
        else:
            right[i:i + len(s)] += s
    pcm = (np.clip(np.stack([left, right], 1), -1, 1) * 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


if __name__ == "__main__":
    main(*sys.argv[1:4])
