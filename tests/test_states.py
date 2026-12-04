"""The words on the panel, the recording window and the tray."""
from localrecorder import shortcut, states


def test_ready_panel_says_how_to_start():
    v = states.panel_lines("Ready", "Ctrl+Alt+R")
    assert (v.status, v.hint, v.primary, v.second) == ("Ready to record", "Or press Ctrl+Alt+R", "Start recording", "")


def test_recording_panel_has_one_button_until_the_limit_nears():
    v = states.recording_lines("00:12:03", "Ctrl+Alt+R", "")
    assert (v.status, v.hint, v.primary, v.second) == ("Recording  00:12:03", "Stop: Ctrl+Alt+R", "Stop", "")
    v = states.recording_lines("03:30:00", "Ctrl+Alt+R", "Limit", 240)
    assert (v.hint, v.second) == ("Stops at 4:00. Keep going?", "Keep going")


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
    assert states.player_hint(recording=False) == "Click a line to hear it"
    assert states.player_hint(recording=True) == "Playback waits until the recording stops, or it would be recorded too."


def test_search_summary():
    assert states.search_summary("", 0, 0) == "Type a word or two from the meeting."
    assert states.search_summary("zebra", 0, 0) == "No transcript has all of these words."
    assert states.search_summary("budget", 1, 1) == "1 line in 1 meeting"
    assert states.search_summary("budget", 5, 3) == "5 lines in 3 meetings"


def test_first_close_says_the_app_is_still_in_the_tray():
    assert states.TRAY_TOAST == ("Local Recorder", "Still running in the tray.")


def test_without_a_working_shortcut_the_panel_offers_none():
    assert states.panel_lines("Ready", "").hint == ""
    assert states.panel_lines("Starting", "").hint == ""
    assert states.recording_lines("00:00:05", "", "").hint == ""


def test_help_says_local_is_private_but_slow_and_names_the_shortcut_only_when_it_works():
    assert "Your calls never leave your PC, so transcripts take a while." in states.help_html("0.5.0", "")
    assert "Ctrl+Alt+R" not in states.help_html("0.5.0", "")
    assert "Ctrl+Alt+R" in states.help_html("0.5.0", "Ctrl+Alt+R")


def test_help_says_the_app_asks_github_once_a_week():
    assert "Once a week it asks GitHub if there is a new version." in states.help_html("0.7.0", "")


def test_help_explains_mark_this_and_names_its_shortcut_only_when_it_works():
    assert "<b>Mark this</b> on the panel marks a moment" in states.help_html("0.7.0", "")
    assert "Ctrl+Alt+M" not in states.help_html("0.7.0", "")
    assert "Ctrl+Alt+M" in states.help_html("0.7.0", "Ctrl+Alt+R")


def test_help_names_the_plugins_that_are_coming():
    assert "Coming as plugins: speaker names, GPU speed." in states.help_html("0.9.0", "")


def test_help_says_the_summary_opens_by_itself():
    assert "opens on its summary when it is ready" in states.help_html("0.9.0", "")
    assert "to-dos" in states.help_html("0.9.0", "")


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
