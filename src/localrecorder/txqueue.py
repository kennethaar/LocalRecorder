"""One transcription at a time; the rest wait in line. The line is kept on disk, the running one
first, so the app goes on with them after a restart. A cancelled one is not picked up again."""
import json
from pathlib import Path


class Queue:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.waiting: list[str] = []

    def place(self, wav: str, current: str, busy: bool) -> int:
        """Adds wav to the end unless it is running or already waiting. Its place in line, or 0
        when it can start now or is the one running."""
        if busy and wav == current:
            return 0
        if wav in self.waiting:
            return self.waiting.index(wav) + 1
        if not busy:
            return 0
        self.waiting.append(wav)
        return len(self.waiting)

    def remove(self, wav: str) -> bool:
        if wav in self.waiting:
            self.waiting.remove(wav)
            return True
        return False

    def next(self) -> str | None:
        """The next one still in its folder; those that left it are dropped."""
        while self.waiting:
            wav = self.waiting.pop(0)
            if Path(wav).exists():
                return wav
        return None

    def save(self, current: str, busy: bool) -> None:
        line = ([current] if busy and current else []) + self.waiting
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(line, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def load(self) -> None:
        try:
            line = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            line = []
        self.waiting = [w for w in line if isinstance(w, str) and Path(w).exists()]
