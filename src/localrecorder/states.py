"""What the screens say in each state. Pure functions, so tests can check the words the user sees
without opening a window."""
from dataclasses import dataclass

LIMIT_MIN = 240        # a session stops after 4 hours unless the user keeps it going
WARN_BEFORE_MIN = 30


@dataclass
class Lines:
    status: str
    hint: str = ""
    primary: str = "Start recording"
    second: str = ""


def panel_lines(state: str, shortcut: str) -> Lines:
    """shortcut: "" where the app cannot set one up, so none is offered."""
    if state == "Ready":
        return Lines("Ready to record", "Or press " + shortcut if shortcut else "")
    if state == "Starting":
        return Lines("Starting...", "Stop: " + shortcut if shortcut else "", "Stop")
    if state == "Saving":
        return Lines("Saving...", "Keep the app open until it is saved.", "Stop")
    return Lines(state)


def recording_lines(elapsed: str, shortcut: str, phase: str, stop_at: int = LIMIT_MIN, app: str = "",
                    ends_in: int = 0) -> Lines:
    """phase: "" normally; "Started" when it started for a call (Discard while the call is on);
    "Ending" when that call ended and it stops by itself in ends_in seconds; "Ended" when a call
    ended during a recording started by hand; "Limit" half an hour before the time limit;
    "Next" when a full file goes on in a new part; "Again" when a part stopped early during a
    call and a new one started."""
    status = "Recording  " + elapsed
    if phase == "Started":
        return Lines(status, "Started for the call in %s" % app if app else "Started for the call", "Stop", "Discard")
    if phase == "Ending":
        return Lines(status, "The call ended. Stops in %d:%02d" % (ends_in // 60, ends_in % 60), "Stop now", "Keep going")
    if phase == "Ended":
        return Lines(status, "The call ended. Stop to save.", "Stop")
    if phase == "Limit":
        return Lines(status, "Stops at %s. Keep going?" % limit_clock(stop_at), "Stop", "Keep going")
    if phase == "Next":
        return Lines(status, "Goes on in a new part: a file holds 5 hours", "Stop")
    if phase == "Again":
        return Lines(status, "Started again: the last part stopped early", "Stop")
    return Lines(status, "Stop: " + shortcut if shortcut else "", "Stop")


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
    transcript is ready, the transcript window takes its place."""
    if tx == "queued":
        return View("Waiting to transcribe", "Cancel")
    if tx == "busy":
        return View("Transcribing", "Cancel")
    if tx == "failed":
        return View("Transcription failed", "Try again")
    return View("Recording saved, but incomplete" if kind == "Incomplete" else "Recording saved", "Transcribe")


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


def others_line(app: str) -> str:
    """What the panel's Others row says it records: only the call app, or the speakers."""
    return "%s only" % app if app else "your speakers"


def update_message(version: str) -> str:
    return "Version %s is out. Click to get it." % version


def tell_line(copied: bool, marks: int) -> str:
    """The panel's links while recording: Tell the others (or what to do with the copied
    notice), and Mark this with how many marks so far."""
    tell = "Copied. Paste it in the meeting chat (Ctrl+V)." if copied else "<a href='tell'>Tell the others</a>"
    return "%s &nbsp;·&nbsp; <a href='mark'>Mark this</a>%s" % (tell, " (%d)" % marks if marks else "")


def mark_tip(at: str, speaker: str, text: str, pressed: str) -> str:
    """Over a mark's ▼: its time and the first words of its line. pressed: when it was
    pressed, if the mark moved back from there to where the line starts; else ""."""
    words = text.split()
    line = " ".join(words[:10]) + ("…" if len(words) > 10 else "")
    tip = "★ %s &nbsp;<b>%s:</b> %s" % (at, speaker, line)
    if pressed:
        tip += "<br>Pressed at %s; moved back to where this line starts. Drag to change." % pressed
    return tip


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
    return "Click a line to hear it"


def match_count(index: int, total: int, query: str) -> str:
    """Beside the search box: "2 of 3", "No match", or nothing before anything is typed."""
    if not query.strip():
        return ""
    if not total:
        return "No match"
    return "%d of %d" % (index + 1, total)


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
    """The Summary tab before its notes are there. status: "" (none yet), waiting, busy, failed."""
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


TRAY_TOAST = ("Local Recorder", "Still running in the tray.")


def help_html(version: str, shortcut: str) -> str:
    """The Help window. shortcut: "" where there is none (then Ctrl+Alt+M is not offered either)."""
    press = " Or press <b>%s</b>." % shortcut if shortcut else ""
    again = "Press it again, or Stop." if shortcut else "Click Stop."
    mark = " (or Ctrl+Alt+M)" if shortcut else ""
    return (
        "<b>Local Recorder %s</b><p>Record your calls. Get a transcript. "
        "Your calls never leave your PC, so transcripts take a while.</p>"
        "<ol><li>Join a call: recording starts by itself (Discard if you do not want it).%s</li><li>%s</li>"
        "<li>The transcript and a summary with to-dos are written for you; the meeting opens on "
        "its summary when it is ready. Click any line of the transcript to hear the call from there. "
        "Space plays and pauses.</li></ol>"
        "<p><b>Mark this</b> on the panel%s marks a moment you need; the transcript shows it.</p>"
        "<p><b>Search</b> in this menu finds words in every transcript; Ctrl+F searches the one you have open.</p>"
        "<p><b>Others</b> is what your speakers played, or in a call only the call app. <b>Me</b> is your "
        "microphone. A bar stays empty while someone talks? Pick the right device in Settings.</p>"
        "<p>The others are not told automatically: click <b>Tell the others</b> on the panel.</p>"
        "<p>Once a week it asks GitHub if there is a new version.</p>"
        "<p>Coming as plugins: speaker names, GPU speed.</p>"
    ) % (version, press, again, mark)
