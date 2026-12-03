# Local Recorder

Record your calls. Get a transcript. Nothing leaves your PC.

## Use it

1. Press **Ctrl+Alt+R** (or **Start recording** on the panel).
2. Press it again, or **Stop**.
3. The transcript is written for you. Click **Open transcript** when it is ready, then click
   any line to hear the call from there.

**Looking for something said?** **Search** in the tray menu searches every transcript, and
the box at the top of a transcript (Ctrl+F) searches that one. Search also lists lines that
mean the same, under **Similar**: *doctor* finds "emails from the hospital", in any language.

Once its transcript is written, a recording becomes an M4A: about 30 MB an hour instead of
700 MB.

## Who said what

| Transcript says | Who | Recorded from |
| --- | --- | --- |
| **Me** | You | Your microphone |
| **Others** | Everyone else in the call | Your speakers or headset |

They are recorded apart, so the transcript never mixes them up. A bar stays empty while
someone talks? Pick the right speakers or microphone in **Settings** (tray menu).

**Only want your own words?** Pick *Only me* on first start, or in Settings.

## Before you rely on it

- The others are not told automatically. Click **Tell the others** on the panel and paste the
  notice in the meeting chat. Follow the rules where you work.
- Muting yourself in the call may not mute the recording.
- At 3:30 it asks **Keep going?** No answer, and it stops at 4:00.
- A call starts the recording by itself (Teams, Zoom, or a call in Chrome or Firefox). Click
  **Discard** on the panel while the call is on if you do not want it; it goes to the Trash.
  Turn this off in Settings.

## Install

Put this folder somewhere it can stay and run `./localrecorder` (Linux) or double-click
`localrecorder.cmd` (Windows).

No admin rights needed. The first start gets a private Python and the app's libraries (a few
minutes). The first transcript downloads the speech model (1.6 GB, and 3 GB more the first
time a meeting is not in English) and the search model (135 MB), once. On KDE Plasma the
shortcut is set up for you; elsewhere bind
`./localrecorder toggle` to a key.

Linux with PipeWire or PulseAudio. openSUSE needs `libgthread-2_0-0` for Qt
(`sudo zypper install libgthread-2_0-0`). Windows 10 or 11: written but not yet tested; the shortcut and Start with the computer
are not built there yet.

## For developers

    python3 -m venv .venv && .venv/bin/pip install -e '.[transcribe]' pytest
    .venv/bin/python -m pytest -q
    LOCALRECORDER_LIVE=1 .venv/bin/python -m pytest -q    # also records from the real devices

Why it is built this way, and what it changed from the Windows MeetingRecorder:
[DESIGN.md](DESIGN.md). Rules for changes: [CLAUDE.md](CLAUDE.md). What changed:
[CHANGELOG.md](CHANGELOG.md).
