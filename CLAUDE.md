# Local Recorder

Python rewrite of the Windows MeetingRecorder (`kennethaar/MeetingRecorder`). One codebase
for Linux and Windows.
Read [DESIGN.md](DESIGN.md) before changing an architectural choice: it records why each one
was made and what it replaced. Do not reopen a decision there without a new reason.

## Source

`src/localrecorder/`:

- `app.py`: the controller, tray and the 200 ms tick. Drives two child processes.
- `capture.py`: the capture helper (child process). Mic + speaker loopback via SoundCard →
  one stereo `.partial.wav`. JSON lines on stdout, `stop` (or EOF) on stdin.
- `transcribe.py`: the transcriber (child process). faster-whisper, resumable parts.
- `live.py`: writes down the recording while it runs (child process), one core per side; the
  transcriber goes on from its live parts after Stop.
- `transcript.py`: rows → `.txt`/`.srt`, echo removal, exact search. Pure.
- `audio.py`: reads WAV or M4A, evens out the sides for playback, shrinks a transcribed WAV to
  M4A (`python -m localrecorder.audio shrink`, a child process).
- `notes.py`: the notes helper (child process). Summary, to-dos, waiting-fors and topics from
  a transcript, by llama.cpp's llama-server (fetched once, pinned, SHA-256 checked) → `<name>.notes`.
- `voices.py`: tells apart the people on the Others side by voiceprint (Wespeaker ONNX) and
  names the ones the user named before (`voices.json`, `<name>.voices`).
- `meaning.py`: search by meaning (an ONNX sentence model, one background thread).
- `states.py`: every word the panel, window and tray show, per state. Pure.
- `windows.py`: Panel, Notice (the recording window), SettingsDialog, Welcome.
- `appid.py`: Windows names the app's notifications Local Recorder (AppUserModelID).
- `background.py`: `Latest`, slow work off the window thread (search, the call check).
- `watchdog.py`: logs window-thread stalls over 0.25 s with where they happened.
- `naming.py`, `wav.py`, `txqueue.py`, `settings.py`, `devices.py`, `instance.py`,
  `shortcut.py`, `paths.py`, `log.py`.
- `localrecorder`: the launcher (bash; fetches uv, `uv sync`, runs the app).
  `localrecorder.cmd` is the same for Windows (curl, tar, certutil; CRLF endings).

Contracts that must not drift:
- WAV: 44-byte header, 48 kHz, 16-bit, stereo, left = Others, right = Me. Same as the Windows
  app; `wav.recover()` depends on the layout. Once transcribed it becomes an M4A (AAC, same
  name, same sides); see DESIGN.md section 9.
- File names: `naming.py`, same scheme as the Windows app.
- Capture and transcriber messages: the JSON keys documented at the top of each module, read
  in `app.py`.

## Run and test

**Waiting for a Windows test:** written down while it records (0.18.3). On Windows, when asked
to test it, follow [docs/windows-test-live.md](docs/windows-test-live.md) and report as it says.

    .venv/bin/python -m localrecorder                  # dev run
    .venv/bin/python -m pytest -q                      # before every commit
    LOCALRECORDER_LIVE=1 .venv/bin/python -m pytest -q # also the real sound devices

Tests set `LOCALRECORDER_HOME` to a temp folder (conftest), never the user's data. Sound a
test plays on the real speakers is only `tests/quiet_tone.py` (22 kHz, above human hearing);
playback checks use a fake output. From a
shell without the desktop session, Qt needs `DISPLAY`, `XAUTHORITY`, `XDG_RUNTIME_DIR` and
`DBUS_SESSION_BUS_ADDRESS` from plasmashell's environment. Use `QT_QPA_PLATFORM=offscreen`
for UI checks that must not show windows.

Test first for behaviour changes: write the test from the requirement, see it fail, then
code. Test what the user sees (`states.py` strings, files on disk), not internals. One test
per behaviour. Never weaken a test to pass.

## Versioning

SemVer in `src/localrecorder/__init__.py` `VERSION` and `pyproject.toml` (keep them equal).
Every change bumps it and adds a `## X.Y.Z - YYYY-MM-DD` entry at the top of `CHANGELOG.md`,
one `- Topic: plain sentence.` item per change.

## Product rules (from the Windows app, still binding)

- Krug: self-evident, short plain words, one obvious action per screen, cut words in half.
- **Mockups first**: before new UI or changed user-facing text, show 3 ASCII options and let
  the maintainer pick. The current screens follow the design approved on 2026-12-01.
- The panel never takes focus and cannot be closed while recording.
- Recording is always visible; never start one silently.
- Never delete or overwrite a recording. Transcripts may be rewritten. The one exception: a
  transcribed WAV is replaced by its M4A, and only after the M4A has been checked.
- Notifications only for errors that need the user, and completion.
- Offer only what works: no setting that does nothing on this platform.
