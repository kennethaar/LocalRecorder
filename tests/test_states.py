"""The words on the panel, the recording window and the tray."""
from localrecorder import shortcut, states


def test_ready_panel_has_one_tell_others_button():
    """Two clicks record: Tell others, then They agreed: Record (A, 2026-12-05)."""
    v = states.panel_lines("Ready")
    assert (v.status, v.hint, v.primary, v.second, v.bookmark, v.cancel) == ("Not recording", "", "Tell others", "", False, False)


def test_recording_panel_has_bookmark_and_stop_until_the_limit_nears():
    v = states.recording_lines("00:12:03", "")
    assert (v.status, v.hint, v.primary, v.second, v.bookmark) == ("00:12:03", "", "Stop", "", True)
    v = states.recording_lines("03:30:00", "Limit", 240)
    assert (v.hint, v.primary, v.second, v.bookmark) == ("Stops at 4:00. Keep going?", "Stop", "Keep going", False)


def test_before_recording_the_panel_says_tell_others_then_they_agreed():
    """Nothing records until the user says the others agreed (B, 2026-12-05)."""
    v = states.ask_lines(1, "Teams")
    assert (v.status, v.hint, v.primary, v.second, v.bookmark, v.cancel) == ("Call in Teams", "", "Tell others", "", False, True)
    v = states.ask_lines(2, "Teams")
    assert (v.status, v.hint, v.primary, v.cancel) == ("Call in Teams", "Paste it in the chat.", "They agreed: Record", True)
    assert states.ask_lines(1, "").status == "Not recording"
    assert states.COPY_NOTICE == "Copy notice"


def test_bookmark_counts_what_was_bookmarked():
    assert states.bookmark_button(0) == "Bookmark"
    assert states.bookmark_button(2) == "Bookmark · 2"


def test_time_limit_warns_once_then_stops():
    assert states.limit_step(209, 240, False) == ""
    assert states.limit_step(210, 240, False) == "warn"
    assert states.limit_step(215, 240, True) == ""
    assert states.limit_step(240, 240, True) == "stop"
    assert states.limit_clock(480) == "8:00"


def test_recording_window_says_what_it_is_doing():
    assert states.notice_view("Saved", "").heading == "Recording saved"
    assert states.notice_view("Incomplete", "").heading == "Recording saved, but incomplete"
    assert (states.notice_view("Saved", "queued").heading, states.notice_view("Saved", "queued").primary) == ("Waiting to transcribe", "Cancel")
    assert states.notice_view("Saved", "busy").primary == "Cancel"
    assert states.notice_view("Saved", "failed").primary == "Try again"


def test_after_the_transcript_the_recording_window_follows_the_summary():
    """It stays open until the summary is there, so nothing goes quiet in between (2026-12-06)."""
    v = lambda s: (states.summary_view(s).heading, states.summary_view(s).primary)
    assert v("waiting") == v("busy") == ("Writing summary", "Open transcript")
    assert v("ready") == ("Summary ready", "Open summary")
    assert v("failed") == ("Transcript ready", "Open transcript")
    assert states.summary_line(0, 0) == "Getting ready..."
    assert states.summary_line(2, 5) == "Part 2 of 5"
    assert states.summary_line(0, 0, "Getting the AI model: 1 of 2 GB") == "Getting the AI model: 1 of 2 GB"


def test_transcribe_line_shows_time_left_once_it_can():
    assert states.transcribe_line(1, 0, 1) == "Getting ready..."
    assert states.transcribe_line(1, 0, 1, "Downloading the speech model, ...") == "Downloading the speech model, ..."
    assert states.transcribe_line(3, 3, 1) == "3% done"
    assert states.transcribe_line(3, 25, 10) == "25% done, about 30 min left"
    assert states.transcribe_line(4, 99, 10) == "99% done, less than a minute left"


def test_tray_status():
    assert states.tray_status(False, 3, 50) == ""
    assert states.tray_status(True, 1, 0) == "Transcribing: getting ready..."
    assert states.tray_status(True, 3, 50) == "Transcribing: 50% done"


def test_shortcut_key_codes_are_qt_codes():
    assert shortcut.key_code("Ctrl+Alt+R") == 0x0C000052
    assert shortcut.key_code("Meta+F9") == 0x10000000 | 0x01000038


def test_player_time_is_short_for_short_calls_and_has_hours_for_long_ones():
    assert states.play_time(7.4, 26) == "00:07 / 00:26"
    assert states.play_time(65, 3 * 3600 + 5) == "0:01:05 / 3:00:05"


def test_playback_waits_while_recording():
    assert states.player_hint(recording=False) == ""
    assert states.player_hint(recording=True) == "Playback waits until the recording stops, or it would be recorded too."


def test_search_summary():
    assert states.search_summary("", 0, 0) == "Type a word or two from the meeting."
    assert states.search_summary("zebra", 0, 0) == "No transcript has all of these words."
    assert states.search_summary("budget", 1, 1) == "1 line in 1 meeting"
    assert states.search_summary("budget", 5, 3) == "5 lines in 3 meetings"


def test_first_close_says_the_app_is_still_in_the_tray():
    assert states.TRAY_TOAST == ("Local Recorder", "Still running in the tray.")


def test_the_shortcuts_are_tooltips_not_words_on_the_panel():
    assert states.panel_lines("Ready").hint == ""
    assert states.panel_lines("Starting").hint == ""
    assert states.recording_lines("00:00:05", "").hint == ""


def _plain(html):
    import re
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_help_starts_with_why_in_the_words_of_the_first_slide():
    title, body = states.slides()[0]
    assert title == "YOUR CALLS, SUMMARIZED AND WRITTEN DOWN"
    text = _plain(states.help_html("0.10.0", ""))
    assert text.index("Your calls, summarized and written down.") < text.index("Record ")
    assert " ".join(body) in text


def test_help_then_says_how_in_three_rows_each_thing_once():
    text = _plain(states.help_html("0.10.0", "Ctrl+Alt+R"))
    rows = ["Record", "Read", "Find"]
    assert [text.index(r + " ") for r in rows] == sorted(text.index(r + " ") for r in rows)
    assert "Ask first" not in text and "Copy notice" not in text   # the menu says it (Krug, 2026-12-05)
    assert text.count("They agreed") == 1 and text.count("Tell others") == 1 and text.count("to-dos") == 1
    assert "Recordings" in text and "Bookmark" in text and "Search" not in text   # one window (2026-12-05)
    assert "Announce recording" not in text and "They agreed: Record" in text and "Tell others" in text
    assert "Tell the others" not in text and "Mark this" not in text
    assert len(text.split()) < 110     # short: it was over 200 words


def test_help_names_the_shortcuts_only_where_they_work():
    assert "Ctrl+Alt+R" not in states.help_html("0.10.0", "")
    assert "Ctrl+Alt+M" not in states.help_html("0.10.0", "")
    assert "Ctrl+Alt+R" in states.help_html("0.10.0", "Ctrl+Alt+R")
    assert "Ctrl+Alt+M" in states.help_html("0.10.0", "Ctrl+Alt+R")


def test_summary_tab_says_how_far_the_summary_is():
    assert states.notes_status("", 0, 0) == "No summary yet."
    assert states.notes_status("waiting", 0, 0) == "The summary is written after the transcript. It starts by itself."
    assert states.notes_status("busy", 0, 0) == "Writing the summary: getting ready..."
    assert states.notes_status("busy", 4, 13) == "Writing the summary: part 4 of 13"
    assert states.notes_status("busy", 0, 0, "Downloading the notes model, only this first time: 1.0 of 2.5 GB.") ==         "Downloading the notes model, only this first time: 1.0 of 2.5 GB."
    assert states.notes_status("failed", 0, 0, error="No graphics chip.") == "The summary could not be written. No graphics chip."


def test_summary_headings_count_what_is_left():
    assert states.todo_heading(2, 1) == "To do · 1 of 2 left"
    assert states.todo_heading(2, 0) == "To do · all done"
    assert states.todo_heading(0, 0) == "To do"
    assert states.waiting_heading(1) == "Waiting for · 1"
    assert states.waiting_heading(0) == "Waiting for"


def test_summary_ready_says_click_to_open_where_a_click_opens_it():
    """Mockup C, 2026-12-05: the notification offers the summary."""
    assert states.summary_ready("Weekly sync", True) == "Summary ready: Weekly sync. Click to open."
    assert states.summary_ready("Weekly sync", False) == "Summary ready: Weekly sync."
    assert states.transcript_ready("Weekly sync", True) == "Transcript ready: Weekly sync. Click to open."


def test_help_says_how_the_summary_is_opened():
    text = _plain(states.help_html("0.17.5", ""))
    assert "Summary ready" in text and "opens when" not in text
