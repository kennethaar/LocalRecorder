"""Retakes the README's pictures from the real windows, with a made-up call (nobody's words).

    .venv/Scripts/python docs/screenshots.py     (Windows)
    .venv/bin/python docs/screenshots.py         (Linux)

It shows each window for a moment, grabs it to docs/*.png and closes it. Nothing is recorded or
played. Run it in dark mode, like the pictures so far.

The pictures are in the order the user meets them (the README follows it): the panel asking
(ask.png), then They agreed (agreed.png), recording (panel.png), the summary (summary.png). They
are taken at twice the size, so they stay sharp on any screen; the README shows them at half.
"""
import os
import sys
import tempfile
from pathlib import Path

DOCS = Path(__file__).resolve().parent
os.environ["LOCALRECORDER_HOME"] = tempfile.mkdtemp()   # never the user's settings
SCALE = 2   # sharp: twice the pixels, whatever the screen's scaling; the README shows half
sys.path.insert(0, str(DOCS.parent / "src"))

ROWS = [
    "0.0\t3.5\tOthers\tOkay, let's start with the budget for next quarter.",
    "4.0\t6.5\tMe\tSure. I looked at the numbers yesterday.",
    "7.0\t11.0\tOthers\tThe cloud bill went up again. It's getting expensive, right?",
    "12.0\t16.0\tMe\tIt adds up. I'll send you a breakdown by Friday.",
    "17.0\t20.5\tOthers\tGreat. Can you also ask Anna about the new licences?",
    "21.0\t23.0\tMe\tYes, I'll ask her today.",
    "24.0\t28.0\tOthers\tAnd I'll get you the travel costs from finance before Thursday.",
    "29.0\t32.0\tMe\tPerfect. Then we decide next week.",
    "33.0\t36.0\tOthers\tGood. Same time next Tuesday?",
    "37.0\t38.5\tMe\tWorks for me.",
]
NOTES = {
    "summary": "The cloud bill went up again, and the budget for next quarter must be set. A breakdown "
               "of the costs comes on Friday; the decision is made next week.",
    "topics": [{"at": 0.0, "title": "Budget for next quarter"}, {"at": 7.0, "title": "Cloud costs"},
               {"at": 17.0, "title": "Licences"}],
    "todos": [{"at": 12.0, "who": "Me", "text": "Send the cost breakdown by Friday", "done": True},
              {"at": 17.0, "who": "Me", "text": "Ask Anna about the new licences", "done": False}],
    "waiting": [{"at": 24.0, "who": "Others", "text": "Travel costs from finance, before Thursday", "done": False}],
}


class StillPlayer:
    """Stands still at the to-do's line: nothing is played."""
    duration, position, playing, error = 1800.0, 13.0, False, ""

    def pause(self):
        pass

    def seek(self, seconds):
        pass

    def play(self, seconds=None):
        pass


def settle(app, w):
    w.show()
    for _ in range(20):
        app.processEvents()


def main():
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication
    from localrecorder import states, transcript
    from localrecorder.windows import Panel, TranscriptWindow

    app = QApplication.instance() or QApplication([])

    saved = []

    def save(w, name):
        shot = QPixmap(w.size() * SCALE)
        shot.setDevicePixelRatio(SCALE)
        w.render(shot)
        shot.save(str(DOCS / name))
        saved.append("%s %dx%d (shown at %d)" % (name, shot.width(), shot.height(), shot.width() // 2))

    # What the user sees first: a call starts and the panel asks. Then They agreed: Record.
    for step, name in ((1, "ask.png"), (2, "agreed.png")):
        p = Panel(menu=None)
        p.show_lines(states.ask_lines(step, "Teams"))
        settle(app, p)
        save(p, name)
        p.hide()

    # The panel while a call is recorded.
    p = Panel(menu=None)
    p.set_recording(True)
    p.show_lines(states.recording_lines("23:41", ""))
    p.set_marks(1)
    p.set_others("Teams only")
    p.set_levels(70, 35)
    settle(app, p)
    save(p, "panel.png")
    p.hide()

    def window(width, height):
        none = lambda *a: None
        w = TranscriptWindow("Budget · Thursday 3 December 2026, 14:00", transcript.parse_rows(ROWS), StillPlayer(),
                             lambda: True, none, none, none, none, marks=[14.0], notes=NOTES)
        w.resize(width, height)
        settle(app, w)
        return w

    # The summary beside the transcript.
    w = window(1120, 750)
    save(w, "summary.png")
    w.close()
    print("Saved in %s:\n  %s" % (DOCS, "\n  ".join(saved)))


if __name__ == "__main__":
    main()
