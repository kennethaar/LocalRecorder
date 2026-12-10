"""What the screens say in each state. Pure functions, so tests can check the words the user sees
without opening a window."""
import sys
from dataclasses import dataclass

LIMIT_MIN = 240        # a session stops after 4 hours unless the user keeps it going
WARN_BEFORE_MIN = 30


@dataclass
class Lines:
    """The panel, one row (Panel C, 2026-12-05): status (the time while recording), hint (a
    line in the meters' place; none: the meters), the buttons, whether Bookmark shows, and
    cancel: the × that says no while it asks first. The shortcuts are the buttons' tooltips,
    not words on the panel."""
    status: str
    hint: str = ""
    primary: str = "Record"
    second: str = ""
    bookmark: bool = False
    cancel: bool = False
    copy: bool = False     # ⧉ by the hint: copies the notice


# Before every recording: nothing records until the others agreed. One click (C, 2026-12-08):
# say it out loud, or copy the notice with ⧉ and paste it; then They agreed: Record.
SAY_IT = "Say you're recording"
COPY_TIP = "Copy the notice"
AGREED = "They agreed: Record"


def ask_lines(app: str = "") -> Lines:
    """app: the call's app, when a call started; "" when Record was clicked."""
    status = "Call in %s" % app if app else "Not recording"
    return Lines(status, SAY_IT, AGREED, cancel=True, copy=True)


def panel_lines(state: str) -> Lines:
    if state == "Ready":   # Record asks; They agreed: Record records
        return Lines("Not recording", "", "Record")
    if state == "Starting":
        return Lines("Loading the recorder...", "", "Stop")   # 3 to 13 s on some PCs: say why
    if state == "Saving":
        return Lines("Saving...", "Keep the app open until it is saved.", "Stop")
    return Lines(state)


def recording_lines(elapsed: str, phase: str, stop_at: int = LIMIT_MIN, app: str = "", ends_in: int = 0) -> Lines:
    """phase: "" normally; "Ending" when that call ended and it stops by itself in ends_in seconds; "Ended" when a call
    ended during a recording started by hand; "Limit" half an hour before the time limit;
    "Next" when a full file goes on in a new part; "Again" when a part stopped early during a
    call and a new one started."""
    if phase == "Ending":
        return Lines(elapsed, "The call ended. Stops in %d:%02d" % (ends_in // 60, ends_in % 60), "Stop now", "Keep going")
    if phase == "Ended":
        return Lines(elapsed, "The call ended. Stop to save.", "Stop", "", True)
    if phase == "Limit":
        return Lines(elapsed, "Stops at %s. Keep going?" % limit_clock(stop_at), "Stop", "Keep going")
    if phase == "Next":
        return Lines(elapsed, "Goes on in a new part: a file holds 5 hours", "Stop", "", True)
    if phase == "Again":
        return Lines(elapsed, "Started again: the last part stopped early", "Stop", "", True)
    return Lines(elapsed, "", "Stop", "", True)


COPY_NOTICE = "Copy notice"


def bookmark_button(count: int) -> str:
    return "Bookmark · %d" % count if count else "Bookmark"


def limit_step(minutes: float, stop_at: int, warned: bool) -> str:
    """"warn" half an hour before the limit, once; "stop" when it is reached."""
    if minutes >= stop_at:
        return "stop"
    return "warn" if minutes >= stop_at - WARN_BEFORE_MIN and not warned else ""


def limit_clock(stop_at: int) -> str:
    return "%d:%02d" % (stop_at // 60, stop_at % 60)


def elapsed_text(seconds: float) -> str:
    s = int(seconds)
    return "%02d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60)


@dataclass
class View:
    heading: str
    primary: str


def notice_view(kind: str, tx: str) -> View:
    """The recording window. kind: Saved or Incomplete; tx: "", queued, busy or failed. Once the
    transcript is ready, summary_view."""
    if tx == "queued":
        return View("Waiting to transcribe", "Cancel")
    if tx == "busy":
        return View("Transcribing", "Cancel")
    if tx == "failed":
        return View("Transcription failed", "Try again")
    return View("Recording saved, but incomplete" if kind == "Incomplete" else "Recording saved", "Transcribe")


# Settings (2026-12-06): speed or memory. Measured on Windows: the speech model 0.7 to 1.6 GB,
# the summary's 4 GB; README's "The price of staying local" has the whole table.
KEEP_AI = ("Keep the AI loaded", "Transcripts and summaries start sooner. Uses about 6 GB more memory.")

# Settings: Names and words (mockup B, 2026-12-09), the row and its box.
WORDS = "Names and words"
WORDS_TIP = "Spelled like this in transcripts and notes. One per line."
WORDS_TOO_LONG = "Too long: the last lines are left out."

# Voices (mockup B, 2026-12-10): the people on the other side, by name once named.
VOICES = "Voices"
VOICES_NONE = "None yet. Click a ? in a transcript to name a voice."
FORGET = "Forget"
NAME_VOICE = "Who is this?"
NAME_VOICE_TIP = "Click to name this voice. Later calls will know it."


def voice_label(speaker: str) -> str:
    """How a speaker shows in the transcript window: a voice not yet named ("Voice 2") as "? 2",
    a name as it is."""
    import re
    m = re.fullmatch(r"Voice (\d+)", speaker or "")
    return "? " + m.group(1) if m else speaker

# Your notes (mockup A, 2026-12-09): pasted after Stop, before the summary; the link, its box,
# and the line while the summary waits for them.
MINE = "Your notes"
MINE_TIP = "Paste your notes from the call. The summary uses them."
MINE_TOO_LONG = "Too long: only the first 3,000 characters are used."
MINE_WAITS = "Summary waits for your notes"


def mine_link(has: bool) -> str:
    return ("✎ " if has else "+ ") + MINE


def mine_note(text: str) -> str:
    from .notes import MINE_LIMIT
    return MINE_TOO_LONG if len(text.strip()) > MINE_LIMIT else ""


def summary_view(summary: str) -> View:
    """The recording window once the transcript is written: it stays until the summary is
    there (2026-12-06). summary: waiting, busy, ready, or failed (none could be written)."""
    if summary == "ready":
        return View("Summary ready", "Open summary")
    if summary == "failed":
        return View("Transcript ready", "Open transcript")
    return View("Writing summary", "Open transcript")


def summary_line(part: int, parts: int, download: str = "") -> str:
    """Under Writing summary: how far it is."""
    if download:
        return download
    return "Part %d of %d" % (max(part, 1), parts) if parts else "Getting ready..."


def summary_ready(name: str, clickable: bool) -> str:
    """The notification that offers the summary (mockup C, 2026-12-05). clickable: a tray
    message, which opens it; without a tray the desktop's notification cannot."""
    return "Summary ready: %s." % name + (" Click to open." if clickable else "")


def transcript_ready(name: str, clickable: bool) -> str:
    """When no summary comes (it could not be written), the transcript is offered instead."""
    return "Transcript ready: %s." % name + (" Click to open." if clickable else "")


def transcribe_line(step: int, percent: int, minutes: float, download: str = "") -> str:
    """One line: how far it is and the time left. Steps 1 and 2 have no percent yet."""
    if step <= 2:
        return download or "Getting ready..."
    line = "%d%% done" % percent
    if 5 <= percent < 100:
        left = round(minutes * (100 - percent) / percent)
        line += ", less than a minute left" if left < 1 else ", about %d min left" % left
    return line


def tray_status(busy: bool, step: int, percent: int) -> str:
    if not busy:
        return ""
    return "Transcribing: getting ready..." if step <= 2 else "Transcribing: %d%% done" % percent


def update_message(version: str) -> str:
    return "Version %s is out. Click to get it." % version


def mark_tip(at: str, speaker: str, text: str, pressed: str) -> str:
    """Over a bookmark on the timeline: its time and the first words of its line. pressed: when it was
    pressed, if the mark moved back from there to where the line starts; else ""."""
    words = text.split()
    line = " ".join(words[:10]) + ("…" if len(words) > 10 else "")
    tip = "Bookmark %s &nbsp;<b>%s:</b> %s" % (at, speaker, line)
    if pressed:
        tip += "<br>Pressed at %s; moved back to where this line starts. Drag to change." % pressed
    return tip


def todo_tip(at: str, who: str, text: str, done: bool, waiting: bool = False) -> str:
    """Over a to-do's ✓ or a waiting-for's ⧗ under the timeline: when, who and what."""
    return "%s %s%s &nbsp;<b>%s:</b> %s" % ("Waiting for" if waiting else "To do", at, " · done" if done else "", who, text)


TELL_NOTICE = ("I'm recording this meeting on my PC for my own notes. Nothing is uploaded or shared "
               "with external services as I only use local AI for transcription. Tell me if you'd "
               "rather I didn't.")


def short_time(seconds: float, duration: float) -> str:
    """"00:07"; with hours when the recording is an hour or longer, so all times line up."""
    s = int(seconds)
    return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60) if duration >= 3600 else "%02d:%02d" % (s // 60, s % 60)


def play_time(position: float, duration: float) -> str:
    """"00:07 / 00:26"."""
    return "%s / %s" % (short_time(position, duration), short_time(duration, duration))


def player_hint(recording: bool) -> str:
    """Playing back during a call would put the clip into the new recording's Others side."""
    if recording:
        return "Playback waits until the recording stops, or it would be recorded too."
    return ""


def match_count(index: int, total: int, query: str) -> str:
    """Beside the search box: "2 of 3", "No match", or nothing before anything is typed."""
    if not query.strip():
        return ""
    if not total:
        return "No match"
    return "%d of %d" % (index + 1, total)


def day_heading(day, today=None) -> str:
    """Above the recordings of one day: Today, Yesterday, or the date (with the year if not this one)."""
    import datetime
    today = today or datetime.date.today()
    if day == today:
        return "Today"
    if day == today - datetime.timedelta(days=1):
        return "Yesterday"
    text = day.strftime("%A %d %B").replace(" 0", " ", 1)
    return text if day.year == today.year else "%s %d" % (text, day.year)


def search_summary(query: str, lines: int, meetings: int, similar: int = 0) -> str:
    """similar: lines found by meaning, listed after the exact ones under SIMILAR_HEADING."""
    if not query.strip():
        return "Type a word or two from the meeting."
    if not lines:
        if similar:
            return "%d line%s that may be about it" % (similar, "" if similar == 1 else "s")
        return "No transcript has all of these words."
    text = "%d line%s in %d meeting%s" % (lines, "" if lines == 1 else "s", meetings, "" if meetings == 1 else "s")
    return text + (", and %d that may be about it" % similar if similar else "")


def notes_status(status: str, part: int, parts: int, download: str = "", error: str = "") -> str:
    """The notes before they are there. status: "" (none yet), waiting, busy, failed."""
    if status == "waiting":
        return "The summary is written after the transcript. It starts by itself."
    if status == "busy":
        if download:
            return download
        return "Writing the summary: part %d of %d" % (max(part, 1), parts) if parts else "Writing the summary: getting ready..."
    if status == "failed":
        return "The summary could not be written." + (" " + error if error else "")
    return "No summary yet."


def todo_heading(total: int, left: int) -> str:
    if not total:
        return "To do"
    return "To do · %d of %d left" % (left, total) if left else "To do · all done"


def waiting_heading(total: int) -> str:
    return "Waiting for · %d" % total if total else "Waiting for"


SIMILAR_HEADING = "Similar"
SIMILAR_LOOKING = "Looking for lines that may be about it..."
SEARCHING = "Searching..."   # the first search reads every transcript: seconds on a big folder


TRAY_TOAST = ("Local Recorder", "Still running in the tray.")

# The panel's Hide button (Hide A, 2026-12-05): with a tray the panel has no X, and each time it is
# hidden a note by the clock says where the app went (Windows 11 tucks new tray icons behind ^).
HIDE_TIP = "Hide. It keeps running in the tray (^ by the clock). Click the red dot to bring it back."
HIDDEN_NOTE = "Still running in the tray.\nClick the red dot (^ by the clock) to bring it back."

BOOKMARKS_HEADING = "Bookmarks"
HIGHLIGHTS_HEADING = "Highlights"
NAMING = "Naming..."   # a highlight the local AI has not named yet


def highlight_tip(start: str, end: str, title: str) -> str:
    """Over a highlight on the timeline: where it is and what the AI named it."""
    return "Highlight %s–%s &nbsp;<b>%s</b>" % (start, end, title or NAMING)
SUMMARIZE_AGAIN = ("Summarize again", "Write a new summary and to-dos? They replace the ones you have now, ticks too.")


def bookmark_line(text: str) -> str:
    """A bookmark in the notes: the first words of its line."""
    words = text.split()
    return " ".join(words[:8]) + ("…" if len(words) > 8 else "")


def slides():
    """[(title, [lines])] from firststart.txt: the first-start slides, and Help's why."""
    from pathlib import Path
    out = {}
    for row in (Path(__file__).with_name("firststart.txt")).read_text(encoding="utf-8").splitlines():
        if row and not row.startswith("#"):
            key, text = row.split("|", 1)
            title, body = out.get(key.rstrip("t"), ("", []))
            out[key.rstrip("t")] = (text, body) if key.endswith("t") else (title, body + [text])
    return list(out.values())


def copy_notes_label(fmt: str) -> str:
    """Copy notes says what it copies: "Copy as email", "Copy for Logseq"."""
    return "Copy as email" if fmt == "Email" else "Copy for " + fmt


TRASH = "Recycle Bin" if sys.platform == "win32" else "Trash"   # where Uninstall moves things


def uninstall_lines(trash: str, models_size: str, folder: str) -> dict:
    """The Uninstall window: what goes (to the Trash, so it can be got back), the one choice, and
    that the recordings stay. models_size: "" when no models are on this PC (then no choice)."""
    return {"title": "Uninstall Local Recorder",
            "what": "Moves the app and its settings to the %s." % trash,
            "models": "Also the models (%s)" % models_size if models_size else "",
            "stays": "Your recordings stay in %s." % folder,
            "go": "Uninstall"}


def uninstall_left(trash: str, left: list) -> str:
    """After Uninstall: what stayed, because it holds the recordings or could not go to the Trash."""
    return "These are still here: they hold your recordings, or could not be moved to the %s.\n\n%s" % (
        trash, "\n".join(left))


def help_html(version: str, shortcut: str) -> str:
    """The Help window: why (the first slide), then how, one row each. shortcut: "" where there
    is none (then Ctrl+Alt+M is not offered either)."""
    title, body = slides()[0]
    record = " <b>%s</b> starts and stops." % shortcut if shortcut else ""
    mark = " (%s)" % "Ctrl+Alt+M" if shortcut else ""
    # Each thing once (Krug, 2026-12-05): why asking first matters is on the slides; Copy notice
    # is in the menu and says what it does.
    rows = (("Record", "Join a call, say you're recording, then <b>They agreed: Record</b>." + record),
            ("Read", "Click <b>Summary ready</b> when it shows. Click a line to hear it."),
            ("Find", "<b>Bookmark</b>%s keeps a moment. <b>Recordings</b> finds words in every call." % mark))
    return ("<b>Local Recorder %s</b><p><b>%s.</b><br>%s</p><table cellspacing='4'>%s</table>"
            % (version, title[0] + title[1:].lower().replace(" pc", " PC"), " ".join(body),
               "".join("<tr><td><b>%s</b>&nbsp;&nbsp;</td><td>%s</td></tr>" % r for r in rows)))
