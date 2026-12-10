# Design: why Local Recorder is built this way

Local Recorder is a rewrite of the Windows MeetingRecorder (AutoHotkey + PowerShell/C# +
WhisperX) as one Python app for Linux and Windows. It started from a port analysis,
PORTING.md (2026-12-02, not in this repository). Some of that plan is
kept, and some is pushed back on. Each decision below says what was chosen, what it replaced,
and why.

## Kept from the Windows app (the parts that earned their place)

- **The recording format.** One stereo WAV, 48 kHz, 16-bit, left = Others (what the speakers
  played), right = Me (the microphone). File names stay
  `yyyy-MM-dd HHmmss - <name> - <8 hex>.wav`, with `- Incomplete` / `- Recovered incomplete`.
  So either app can transcribe the other's recordings, and folders can be shared. Since 0.5.0
  a transcribed recording becomes an M4A of the same name (section 9); the Windows app does
  not read those.
- **Two channels instead of speaker detection.** This is the core idea, and the research
  (below) shows the best similar projects converged on it too.
- **Clock-paced output.** Every device runs on its own clock. Output is paced by the PC clock,
  0.3 s behind. A device running ahead loses up to 1 % of its oldest audio per read; one behind
  is padded with silence. A silent speaker that delivers nothing still gets silence in the
  file. `capture.py` is a direct port of `Capture.cs`'s `AudioFeed`.
- **Crash safety.** The header is rewritten every second; a `.partial.wav` left by a crash is
  repaired at the next start. The capture runs in its own process, and if the app dies the
  helper saves what it has as `- Incomplete`.
- **Resumable transcripts.** Each side is saved as a part when it is written down, so a crash
  or Cancel resumes where it stopped. One transcription at a time; the line survives a
  restart.
- **Echo removal** (#27), with the original test cases, and one change. Lines are now split
  where the words pause, which keeps the turns of a call in order. Because those short lines
  have tight times, an echo line must now overlap what Others said (0.5 s slack), not merely
  come within 2 s of it. The 2 s window deleted the user's own words when they repeated what
  was just said ("I will send the budget report"). A missed echo leaves duplicate text; a
  false one loses what you promised. The second is worse.
- **The approved minimal UI** (2026-12-01): a one-button panel that never takes focus, one
  window that turns from Recording saved into Transcribing, Cancel always visible, a 5-item
  tray menu, the speaker picker beside the mic picker, Tell the others, Only me, and the 4-hour
  limit with Keep going. ("Meetings are mostly in" went in 0.5.0: the app picks the model from
  the language it hears, section 10.)
- **No Transcript ready window** (0.6.0, mockup A, 2026-12-03): it only led to the transcript,
  one window too many. When the transcript is done, the transcript window opens in the
  recording window's place, with Rename beside the name and Show in folder at the bottom. Not
  during another call: then only the tray message says it is ready. Recordings in the tray
  menu open the transcript directly once there is one.

## Pushed back on

### 1. One app on both systems, not AHK on Windows plus tkinter on Linux

PORTING.md suggested prototyping "keep AHK on Windows, add a Linux tkinter front-end" first.
That is two UIs forever, and every change twice, with tests in two languages. AutoHotkey also
needs an install, which breaks the "drop a folder and run it" promise. Python runs on both, and
so does everything below. **One codebase.**

### 2. Qt (PySide6), not tkinter

The panel has three hard requirements: stay on top, never take focus (the user is typing in a
call), and a tray icon. tkinter has no tray; pystray on KDE Wayland is unreliable (PORTING.md
already expected "panel only"). Qt's `QSystemTrayIcon` speaks KDE's StatusNotifierItem
natively, and on Windows it is the normal tray. `WindowDoesNotAcceptFocus` and
`WA_ShowWithoutActivating` give the never-takes-focus panel. Qt is ~100 MB, which is nothing
next to a 1.6 GB speech model.

**Wayland caveat, found while building.** A native Wayland client may not keep itself on top,
place itself, or refuse focus. The compositor decides. So on Linux the app runs through
XWayland (`QT_QPA_PLATFORM=xcb`) unless the user overrides it. PORTING.md did not cover this.

### 3. One capture library for both systems, not `pw-record` subprocesses

PORTING.md proposed spawning `pw-record`/`ffmpeg` for the mic and the monitor on Linux, and
keeping NAudio on Windows. That gives two processes per recording, each on its own clock, and
then stitching them. That is the drift problem `Capture.cs` solved, recreated outside the
code that solved it. It also keeps two capture stacks.

**SoundCard** (bastibe/SoundCard, BSD, 770★) records a speaker's loopback through WASAPI on
Windows and the PulseAudio monitor on Linux (PipeWire's pulse server), with the same Python
API. It was tested on the development PC: the monitor captured a played tone at exactly the
level played, and a USB webcam microphone on the other channel. With it the whole NAudio / `Capture.cs` / in-memory C#
compile / `Backend.ps1 -Mode Setup` stack goes away.

Known SoundCard loopback quirks on Windows (issues #166, #168): no data while nothing plays.
The clock-paced writer already pads silence, which is exactly why `Capture.cs` was built that
way.

### 4. JSON lines over pipes, not `status.ini` polling

PORTING.md called the file IPC "the best port asset". The process split is worth keeping. The
*files* were the price of AutoHotkey, which cannot host audio and can only poll files:
- UTF-16 INI files replaced atomically,
- a retry loop because Windows refuses to replace a file during a read (#7),
- a `.levels` file rewritten every 50 ms,
- `stop.signal`,
- a parent-PID check.

Now each helper is a child process that writes one JSON object per line to stdout and reads
`stop` on stdin. When the app dies, stdin closes, and that is the stop signal. Same isolation,
no files, no polling, no race.

### 5. faster-whisper, not WhisperX (no torch)

The app never uses WhisperX's headline feature, speaker detection, because the channels already
say who spoke. What WhisperX added beyond faster-whisper was word timing, and it cost:
- **torch**, whose default Linux wheel pulls the CUDA libraries (several GB) on a box with no
  NVIDIA GPU,
- a word-timing model per language. For Norwegian, the default was a 3.7 GB model that took as
  long as the transcript (#26).

faster-whisper's `BatchedInferencePipeline` is the same speech model (CTranslate2 int8) and
the same Silero VAD speech finder, without torch. The trade-off: subtitle times come from
Whisper's own segments, not wav2vec2 alignment. They are slightly less tight, which is fine for
a meeting transcript.

The WAV is also read by our own code, as `Transcribe.py` did. faster-whisper's reader broke
during this build, because PyAV 19 dropped an argument it passes.

### 6. uv, not a hand-rolled python-build-standalone bootstrap

PORTING.md picked python-build-standalone plus a per-OS bootstrap script. uv *is* that: it
downloads python-build-standalone and installs locked wheels, in one static binary. The launcher
fetches uv once (checked against its published SHA-256) into the app's data folder, then
`uv sync` does the rest. It needs no admin rights and installs nothing system-wide. The
source folder stays clean (the env lives in `~/.local/share/localrecorder/env`).

### 7. The global shortcut: kglobalaccel over D-Bus, plus a CLI

Wayland forbids apps from grabbing keys. `localrecorder toggle` talks to the running app over
a local socket (no Qt import, so it answers fast). On KDE the app registers that command with
kglobalaccel over D-Bus, exactly as System Settings stores a command shortcut. On other
desktops it tells the user which command to bind. Agreed with PORTING.md on kglobalaccel. The
difference is registering through D-Bus: kglobalaccel overwrites `kglobalshortcutsrc` while it
runs, so writing that file does not work.

### 8. Not ported (yet), on purpose

- **Teams auto-start.** Teams on Linux is a browser tab, so there is no ConsentStore to read.
  The natural Linux signal is "an app is recording from the microphone" (PipeWire
  source-outputs). But a dictation app (Handy) may use the microphone all day, so a naive version
  would start recordings while you dictate. It needs an allow-list (browsers, teams-for-linux,
  Zoom) and probably a "call audio is playing too" check. That is a real design, so it is not in
  v0.1. **v0.1 is manual: the shortcut or the button.**
- **Outlook meeting names.** COM is Windows-only. Rename covers it.
- **The in-app help system** (Show me badges, live screenshots, What's new generator, update
  check). For a three-screen app that Krug-style design makes self-evident, this machinery
  costs more than it helps. v0.1 has a one-screen Help. If it turns out to be needed, it can be
  added back.

### 9. Recordings become M4A once transcribed (0.5.0)

A WAV is 700 MB an hour; a long meeting was 1.2 GB. Kept as WAV, a few weeks of meetings fill
a laptop. The WAV stays while it is needed: it is written as the call happens (crash safety,
`wav.recover()`), and read by the transcriber. Once the transcript is written, `audio.py`
encodes an AAC M4A (64 kbit/s stereo, about 50 MB for 105 minutes), checks its length and
that its end can be read, and only then removes the WAV. Not while it is being transcribed,
waiting, or open in a transcript window. No setting: the M4A plays on a double-click and in the
app, so there is nothing to choose. Recordings are never removed after that: deleting a
meeting by age was weighed (2026-12-03) and turned down, because losing a meeting you
later need costs more than the few GB a year of M4A. PyAV, already brought by faster-whisper,
does the encoding, so there is no ffmpeg to install.

### 10. The speech model is picked from the language (0.5.0)

The setting "Meetings are mostly in English / another language" asked the user something the
app finds out by itself: it detects the language from the loudest 30 s before writing anything
down. English goes to large-v3-turbo; any other language to large-v3, which turbo trails
outside English. The language is found with turbo, so an English meeting loads one model; a
Norwegian one loads the second after a few seconds. The `Model` key stays in settings.ini,
unused, so the file still matches the Windows app's.

0.8.0: English now goes to NVIDIA Parakeet TDT 0.6B v2 (int8 ONNX, 660 MB, run by onnx-asr
on the onnxruntime the app already has, so still no torch). Turbo still finds the language.
Measured 2026-12-04 on the first 10 minutes of a real 105-minute call (Core Ultra 7 255U,
7 threads): Others 128 s, Me 19 s. Whisper turbo took about 300 s and 34 s for the same
share of that call.
Parakeet takes no hint, so names in the hint no longer steer the spelling; it writes them as
heard. Whisper's speech finder (Silero VAD) cuts each side into stretches of at most 30 s,
and lines split where words pause, as before. Considered and left: Handy's Nemotron
streaming GGUF (needs Handy's own engine; made for live dictation) and FUTO's Whisper
fine-tunes (fast only for short clips; smaller, so less accurate on a meeting).

### 11. Search by meaning, beside the exact words (0.5.0)

Typed words must match exactly, so "doctor" never found "the hospital". A word list would
never be complete and would need one per language. Instead `meaning.py` uses
paraphrase-multilingual-MiniLM-L12-v2 (int8 ONNX, 135 MB, runs on onnxruntime and tokenizers,
which faster-whisper brings). Each transcript is indexed once in the background (about 25 s
for two hours): every line alone, and every line with its neighbours, since "Yeah." means
nothing alone. A search scores the stretches and shows those 3.5 standard deviations above the
rest; of a run of neighbours that all match, only the line that matches best by itself; never
the neighbours of an exact match. Measured on a real 105-minute call, it was tried against
multilingual-e5-small and -base: e5 missed doctor → hospital and Norwegian → English, and
pulled in filler. Exact matches stay first; the rest follow under **Similar** (mockup A,
2026-12-03), so there is no mode to pick.

0.5.1: a line also counts when it stands out by itself (3.5 standard deviations over every line
of four words or more), not only with its neighbours. In the same call, "very expensive"
missed "Claude is crazy expensive, right?": the best line alone (4.7), but its neighbours
were about something else and pulled the stretch to 3.4. Doctor → hospital is unchanged.

### 12. Each side evened out on playback, the file left alone (0.5.0)

A headset microphone was about 6 dB louder than the call and clipped (217 half-seconds at full
scale in one meeting). The player measures each side's speech level on 800 spots across the
recording (0.6 s, in the background when the window opens) and turns each to -20 dBFS before
mixing. The recording is never changed, so nothing is lost if the measure is off. Clipping that
happened while recording cannot be undone; a lower microphone level in the system settings
prevents it.

### 13. In a call, Others is the speakers (0.7.0, undone in 0.19.2)

0.7.0 recorded only the call app in a call (`callaudio.py`: process loopback on Windows,
`parec --monitor-stream` on Linux), so music and notification sounds stayed out. Undone on
2026-12-07:

- **It did not work in Teams.** A 53-minute Teams call recorded Others as silence. New Teams
  plays calls from its SlimCore process (`ms-teams.exe --module_name=SlimCore`, owner of Teams'
  playback session). In a test call the speakers peaked at 0.55 while process loopback of
  ms-teams.exe, of SlimCore itself and of WebView2's audio service heard nothing.
- **It left out sound played for the meeting** from another app, such as a shared video.
- **The maintainer plays nothing else during meetings.** The problem it solved does not happen.

A safety net was tried first (watch the speakers, switch when the app stays silent while they
play), but it lost the first 20 s of each call and kept a feature that fails in the main call
app. Only "record the speakers" is left: one way, no process lists, no scan. If "music lands in
Others" comes back, see TueJon/meetingrec under Similar projects, and test Teams first.

### 14. A weekly update check, said in Help (0.7.0)

Someone who downloads a ZIP never learns of a new version. Chosen (2026-12-03): once a week
the app reads the version in `pyproject.toml` on GitHub and says so once per version. It is the
only request the app makes by itself after the downloads, so Help and the README say it, and
"Nothing leaves your PC" became "Your calls never leave your PC". Its memory is `update.json`,
not settings.ini, which stays the same as the Windows app's.

### 15. Marks on the timeline and beside the scrollbar, dragged to a line (0.8.0)

0.7.0 showed each mark as a ★ Marked row and stepped through them with ▲ ▼: no overview,
and the third mark took three clicks. Of seven mockups (2026-12-04), the maintainer picked "the
mix": a ▼ over the timeline for listening, a tick beside the scrollbar for reading, neither a
new row. People press after hearing the thing, so a mark shows at the start of the latest line
still being said or ended at most 10 s before; the .marks file keeps the time pressed, so the
rule can change. A drag moves a mark a second a pixel (the bar is otherwise ~10 s a pixel),
snapping to line starts, with a lens of the call and the lines around it; ← → move a chosen
mark a line. A moved mark is written back. Left out: the suggested todos of that mockup (no
model suggests them yet) and the button back to the playing line (the line is followed already).

### 16. Summaries by llama.cpp on the graphics chip, each item checked against the transcript (0.9.0)

The transcript window opens on a **Summary** tab: the summary, To do and Waiting for (ticked
off, kept in `<name>.notes`), and topics, each time a link to its line. Of three mockups
(2026-12-04), the maintainer picked tabs (C), named the tab Summary and made it the default.

The model is Qwen3-4B-Instruct-2507. Measured 2026-12-04 on a real 1 h 43 min call (Core
Ultra 7 255U, Intel iGPU), the same model, prompt and checks on both engines:
- **onnxruntime-genai** (int4, CPU; already near the app's onnxruntime): 29.4 min.
- **llama.cpp**, Vulkan build (Q4_K_M, iGPU): **9.6 min**. Chosen. Vulkan runs on Intel, AMD
  and NVIDIA alike, so no per-vendor build; where it will not start, the same build runs on
  the CPU. It is one more program, so it is pinned to one release and checked against its
  SHA-256, fetched by the notes helper the first time (not by the launcher, so a PC that
  never writes a summary never fetches it). llama-server listens on 127.0.0.1 only.
- Phi-4-mini (ONNX) was unusable.

A 4B model invents to-dos: it listed advice as to-dos and gave "Me" promises others made. So
the model copies the words each item comes from; an item whose words are not in that piece
is dropped, the speaker is taken from the transcript, and a yes/no question checks it once
more. A JSON schema (llama.cpp's grammar) keeps every answer readable. Waiting-fors are still
weak: the model finds few. The section stays, empty lists say "None found."

Two stalls in testing were the PC going into Modern Standby, which pauses programs: the
helper keeps the PC awake while it works (Windows). It runs after the transcript, one at a
time and never during a recording, so a call never shares the graphics chip with it.
Not chosen yet: OpenVINO GenAI (Intel only) and the DirectML build of onnxruntime-genai.

### 17. Notes beside the transcript, a one-row panel (0.11.0)

0.9.0 put the notes on a Summary tab: the to-dos and the line they come from were never in
view together, and Copy notes and Copy text sat on different tabs. Of three mockups each
(2026-12-05, after looking at other recorders on GitHub: anarlog and meetingrec put notes
and transcript in one view), the maintainer picked C for both screens:
- **The window**: the notes on the left, the transcript on the right; below 860 px wide the
  notes go on top (at most 45 % of the height). Each copy button sits above what it copies.
  Show in folder, Show text file and Transcribe again moved behind ⋯: done rarely.
- **The panel**: one slim row. The time, a meter per side, Announce recording (gone in 0.15.0), Bookmark, Stop,
  ⋯ (the tray's menu, now there with a tray too, with Rename while recording). A status line
  ("Started for the call in Teams", "The call ended") takes the meters' place, and Discard or
  Keep going takes Bookmark's. The shortcuts became tooltips, and "Click a line to hear it"
  went: teach once (the first-start slides), not on every screen.
- **Words**: Mark this became Bookmark (what podcast and audiobook apps call it), and Tell the
  others became Announce recording, then Announced, which copies the note again. Only the
  words on screen changed: the file stays `<name>.marks`, so recordings already saved keep
  their bookmarks, and the KDE shortcut, registered once, keeps its name.

### 18. A start in about 2 seconds, a transcript in under half a second (0.12.0)

Measured on a Windows 11 PC with real-time scanning, where every DLL load is slow:
- **The transcript is one QTextBrowser**, not a QLabel per line. 1,468 word-wrapped labels
  took 1.5 s (3.6 s rich text) to lay out; one document takes 0.04 s. Lines are paragraphs
  mapped to their index; the playing line is painted, not styled (a style sheet per line made
  Qt polish slow too).
- **Nothing heavy is imported to show the panel or open a transcript**: numpy (2.5 s cold),
  PyAV (5 s), urllib/OpenSSL, shutil (bz2, lzma) are imported where used. An M4A's length is
  read from its mp4 header (`audio.length`), so opening needs no PyAV. Once the panel shows,
  `App.warm` loaded them in a thread (DLL loads release the GIL). That was wrong on Windows, see
  section 25: the engine loads them now, in its own process. The player measures the sides'
  levels a second after opening, not while the window is built.
- **⋯, ▶ and ⏸ are drawn icons**: Segoe UI lacks them, and Qt took 0.15 to 0.18 s each to
  find another font.
- **The launcher** starts the env's base pythonw.exe with `__PYVENV_LAUNCHER__` (what the venv
  redirector does, which cost 0.6 s and up to 10 s), set only after uv has run. It skips
  `uv sync` when uv.lock and pyproject.toml match the copies saved in the env after the last
  sync. `__main__` hides bz2 and lzma while PySide6 loads (0.27 s; this process reads no such
  archive).
- Not done: GDI fonts (0.15 s faster, but text looks different); the rest is Python and Qt
  starting.

### 19. Uninstall to the Trash, a log safe to share, the shortcuts on Windows (0.13.0)

- **Uninstall moves, never deletes.** Everything the app put on the PC goes to the Recycle Bin
  (the Trash on Linux), so a mistake can be undone; recordings are never touched, and a folder
  that holds them is left where it is. One choice: the models, because the Hugging Face cache
  is shared with other apps. uv's Python and cache go only when the app fetched uv itself.
  Files the running app uses cannot be moved on Windows, so a hidden PowerShell waits for the
  app to exit, then recycles them (`Microsoft.VisualBasic.FileIO`, `SendToRecycleBin`). On
  Linux a file in use can be moved, so the app moves them itself and exits. A developer's git
  clone is never the app folder. Windows may still delete outright an item larger than the
  Recycle Bin's size limit; that is Windows' rule, not ours.
- **Copy for a bug report**, beside Open log file. The log names files, devices, the user
  and, in the summary's checks, words from the calls. The report keeps one line per line and
  takes out what is private: meeting names (naming.py's scheme), quoted words, the to-dos the
  checks left out, renames, known device names, the user name, and paths as `<recordings>`,
  `<app>` and `~`. Best effort, so the README still says to glance at it.
- **Ctrl+Alt+R and Ctrl+Alt+M on Windows** by `RegisterHotKey`, on a thread of their own
  (`winkeys.py`), so Qt needs no native event filter. Section 7's reason (Wayland forbids
  grabbing keys) does not hold on Windows. Set up at each start; nothing is stored. A key
  another app holds (the old AHK MeetingRecorder uses the same two) is left out of every screen
  rather than shown and not working. The keys are fixed on Windows for now: changing them
  needs a key-capture window, which needs its own mockups. Change... shows only on KDE, the
  one place it opens somewhere to change them.
- **Not built**, from the same UX review: a Storage section in Settings. Raw audio already
  shrinks to M4A by itself, deleting recordings breaks the first rule, and the models' size
  is shown where it matters, in Uninstall.

### 20. Announce on every recording, in the call's language (0.14.0)

Announce recording was a button one had to remember. Of three mockups each (2026-12-05) the
maintainer picked A for the banner and 1 for the editor:
- **A banner the user must answer**, a second row on the panel: "Tell the others you're
  recording." [Copy note] Not now. On every recording, gone after either click; a session's next
  part (full file, or started again in a call) remembers the answer. Krug's rule decided the
  shape: users click whatever makes a banner go away, so the big button is the right thing to do
  (copy), and the banner stays short. The chattiness asked for belongs in the note others read,
  which is now the user's to write. The panel still never takes focus.
- **One note per language** (`announce.py`, `announce.json` in the app folder), English falling
  back to the built-in text. The language suggested is the one most of the last 5 transcribed
  calls were in that has a note; before any call, the computer's language. The call's language
  is not known while it is being recorded (only the transcriber finds it), so the note is
  chosen from earlier calls, never guessed live.
- **Written by the summary's local AI, never during a call.** A call heard in a language with
  no note gets one from the same llama-server run as its summary (`notes --announce LANG`):
  the server is up already, so it costs seconds. Settings' Write it with local AI runs the same
  helper alone; it waits while a summary is being written, so two servers never share the
  graphics chip. A failed translation after a summary is only logged.

### 21. The notice in the banner only, built in for the north of Europe (0.15.0)

The maintainer drew the panel again (2026-12-05):

    ● 00:00:12  Others ─────  [Bookmark] [■ Stop] [⋯]
                Me     ─────
    Tell others you're recording.       [Copy notice]  ×

- **Announce recording left the row.** With the banner on every recording, a second button
  for the same thing was noise. Once the banner is answered the row is the time, the meters,
  Bookmark, Stop and ⋯. "Not now" became ×, and "note" became **notice**, so it no longer
  sounds like the summary's notes.
- **Built in for English and nine Northern European languages** (Swedish, Norwegian, Danish,
  Finnish, Icelandic, Estonian, Latvian, Lithuanian, German): ten short lines cost nothing,
  and those users get a good notice before their first call. The local AI still writes any
  other language. A built-in notice changed in Settings is kept; emptied, the built-in one
  comes back.
- **In `notices.txt`, not in code**, one `code|text` line each, so a translator changes one
  line in a pull request. A test checks every line names a known language, once.

### 22. Ask first: nothing records until they agreed (0.16.0)

The banner came after the recording had started, so a call was on tape before anyone was told.
The maintainer's rule (2026-12-05): recording does not start before the user confirms they told
the others and got a yes. Of three mockups (one row; two steps; a tick box) the maintainer
picked B, the two steps:

    ○ Call in Teams                          [Tell others]  ×
    ○ Call in Teams   Paste it in the chat.  [They agreed: Record]  ×

- **The button is the instruction.** "Tell others" copies the notice; only then does
  "They agreed: Record" show. One click more than before, on purpose: the confirmation cannot be
  skipped past. × (or Hide) says no and nothing is written.
- **The same for a call and for Record or Ctrl+Alt+R.** A call that ends before the yes takes the
  question away. A session's next part (full file, or started again in a call) does not ask
  again: the same people already agreed.
- **Two clicks, not three (0.16.1).** Record before Tell others was a step too many: the idle
  button is Tell others (mockup A of three). The menu's Start recording keeps its name.
- **The recorder loads while it asks (0.16.1).** Starting the capture helper took 3 to 13 s on
  Windows (numpy's DLLs), and a Stop in that time saved nothing. It starts with `--ready` when
  the panel asks, and records on `go <path>`; × or Hide ends it.
- **The devices open while it asks (0.17.5).** Opening them after the click took 0.5 to 1 s,
  so the first words after They agreed were lost. The helper now opens them when the panel asks
  and throws away what they hear; `go` keeps all from that instant on. Nothing is written
  before the yes. Windows shows its microphone-in-use mark while the panel asks: the price of
  not losing the first words. A click before the helper has loaded still waits for the load.
- **Each thing once (0.16.3).** Krug: the README, slides, Help and Welcome had told the
  ask-first rule up to three times each. Now why (the law) is told where you ask: the Tell others
  slide and README step 2. Help says how, the slides say why; neither repeats the other's list.
- **The banner and Discard are gone.** Both were for a recording already running; with the yes
  first, there is nothing left to tell or to throw away. Copy notice stays in the menu.
- **The tagline follows it:** "Your calls, summarized and written down. On your PC only."
  "Unless you share it" was cut (Krug): nobody wonders about it.

### 23. Highlights named by the local AI; one Recordings window (0.17.0)

The maintainer asked (2026-12-05) to mark moments after the call too, with in and out points, and
to see where the to-dos are on the timeline. Mockups picked: a Bookmark button by play (A), lines
selected and right-click Highlight (B), only after recording; a ✓ row under the bar (B), with a
⧗ for each waiting-for in the same row (A, 0.17.1).

- **A highlight is lines, not seconds.** It runs from its first line's start to its last line's
  end, so it always holds whole sentences; dragging an end on the bar snaps to another line's
  start or end. `<name>.highlights` (JSON) sits beside the recording and follows a rename, as
  `.marks` does. Overlapping highlights join.
- **The AI names it, the app writes it.** The notes helper's `--highlights` mode asks the same
  local model for a 3 to 6 word name per new highlight and only prints it; the app writes the
  name into the file if that highlight is still there unchanged. A highlight moved or removed
  meanwhile is left alone. One local AI job at a time: summaries first.
- **Recordings and Search are one window (A).** No words typed: every recording under its day.
  Words: the hits, as Search showed them. The tray menu lost its Recordings submenu and Search.
- **Uninstall moved into Settings (B)**, its own last section, hidden while recording.
- **The recording window opens by the tray (0.16.5)**, not where the panel was: that could be the
  middle of the screen.
- **The panel opens by the tray too, and is on top only while it asks or records (0.17.3).**
  Its remembered place put it mid-screen, and idle it sat over every window. Idle, it is
  information, not a call to act: others may cover it and the tray brings it back. Asking and
  recording keep it in view (section 2's on-top need is for those). Without a title bar, its
  title line is shaded like one.
- **Summary ready offers the summary; nothing opens by itself (0.17.5, mockup C of three).**
  The transcript window opening when the transcript was done took over the screen, a minute
  before the summary it led with. Now the recording window closes, and one notification,
  Summary ready, opens the summary when clicked. Transcript ready shows only when no summary
  could be written. The recording window is on top only while a recording runs, as the panel.
  (0.19.0: the recording window now stays until the summary is there; section 26.)

### 24. The window thread only draws and reacts (0.17.6)

Measured on beta with 200 and 1,000 one-hour transcripts:
- **Search all recordings held the window 1.3 s per keystroke** (5.4 s at 1,000): every
  transcript read and matched, then 300 line widgets built, all on the window thread. Now
  `background.Latest` runs the read and match on one thread and hands back only the latest
  query's result; the list is drawn in 15 ms slices per turn of the event loop. The window
  thread now spends under 30 ms per keystroke; a repeat search takes 30 to 130 ms.
- **A full garbage collection paused every thread for 0.2 s** once the transcript cache held
  a million objects (a thousand meetings). `gc.freeze()` after each load moves them out of
  the collector's walk. A thread alone did not help: the collection holds the GIL.
- **The 2-second call check** (two to three `pactl` calls, 1.5 s timeout each; the registry on
  Windows) runs on its own thread; a poll that finds the last one still running is skipped.
- **A watchdog** logs every window-thread stall over 0.25 s with where it was (the stack's
  innermost app frames). Windows was not measured here: its log will say what to move next.
  Left on the window thread for now, as each is short on Linux: Settings listing the sound
  devices (0.12 s), opening a transcript (0.04 s), the start-up recovery scan.
- **Waiting says what for** (option A of three, picked for Krug: plain words, no seconds
  counter, no progress bar faking a known length). The panel says Loading the recorder...
  instead of Starting...; a search not done in 0.3 s says Searching...

### 25. The window process only draws: an engine for the heavy libraries, helpers started off the window thread (0.18.0)

Measured on a Windows 11 Enterprise PC with Defender for Endpoint (0.17.7 log): the panel did not
answer for 11.5 s after the start, the recording window took 7.3 s, and a click on Summary ready
opened the transcript 10.3 s later, behind the other windows (Windows only lets a window come to
the front shortly after a click). Two causes, both in the window process:
- **A DLL being loaded holds Windows' loader lock**, and every new thread (and some window work)
  in that process waits for it. The GIL is let go, which is why section 18 thought a thread was
  enough. `import av` alone took 6 s here, every time; meanwhile starting a thread on the window
  thread waited up to 2.3 s, and in the app 11.5 s.
- **Starting a process blocks the thread that starts it**: 0.5 s on a quiet PC, 10 s on a busy
  one. QProcess.start() did it on the window thread.

What AutoHotkey got right without trying: one small process that loads nothing big. So:
- **The engine** (engine.py), one helper started with the app, does all that needs numpy, PyAV,
  SoundCard, onnxruntime or OpenSSL: playing a recording, search by meaning, listing the devices
  and the test bars in Settings, the update check. JSON lines, as the other helpers. The window
  side (RemotePlayer) answers a click at once and the engine's reports set it right; a report
  older than the last command is ignored. If the engine ends, the next request starts it again.
- **child.Child** replaces QProcess: start() hands the job to one launcher thread, made at the
  start before anything loads, and returns. Writes before the process runs are sent once it does.
- A test starts the app in a fresh process, opens a transcript and plays it, searches and opens
  Settings, and fails if any heavy library was loaded (tests/test_window_process.py).
- Measured after, on the same PC, with the recorder, engine and M4A helper all loading at once:
  no window-thread stall over 0.25 s; the app up 1 s after Python started; a transcript open in
  0.08 s.

Kept: one process per helper (section 4); the recorder loaded ahead (0.17.7); the transcriber and
the notes helper started per job, as they run for minutes.

0.18.1, same PC: each helper was two processes, the env's pythonw.exe (a redirector) and the base
Python it starts; the recorder was ready 14 s after the start. Helpers now start the base Python
with __PYVENV_LAUNCHER__, as the launcher does for the app (Python takes that variable out of its
own environment, so it is not inherited). Windows are kept whole on the screen by the DWM frame,
which Qt does not know before a window shows, and a window the user asked for is brought in
front by joining the input of the app in front for a moment (Windows' foreground lock ignores
activateWindow() otherwise). That last one could not be reproduced in a test: input a test makes
counts as the test's own.

### 26. No gaps between windows; speed or memory is the user's choice (0.19.0)

The maintainer asked (2026-12-06) for no moment where nothing shows. Picked by Krug, to be
reviewed by the maintainer:
- **The launcher's window waits for the app's window.** It closed the moment Python started,
  and the panel came a second or more later. The app makes the file `LOCALRECORDER_READY` names
  300 ms after the panel shows (`paths.tell_launcher`); the launcher looks once a second, at
  most 20 s. Anything that shows no window (`--help`, the app already running) says so at once.
- **The recording window stays until the summary is there.** Section 23 closed it when the
  transcript was done, and the summary came minutes later with nothing on screen. Now it says
  Writing summary, with Part n of m, then Summary ready with Open summary. Still nothing opens by
  itself, and the Summary ready notification only comes when that window was closed.
- **Recordings ▾ in the transcript window**, beside ⋯: the 25 newest under their day, this one
  ticked, and All recordings... for the rest and search. A pick takes this window's place. The
  list is read off the window thread (section 24).
- **Keep the AI loaded**, in Settings, off by default. On, the transcriber and the summary
  helper get each job on stdin (`--stay`) and keep their models: the speech model (0.7 to
  1.6 GB) and llama-server (4 GB on the graphics chip). Measured: a second transcript 14 s
  instead of 40 s. Off, or the app exiting, closes their stdin and the memory is free. A kept
  Whisper model finds the language, so the fast model is not loaded beside it. Between jobs the
  summary helper lets the PC sleep again. The recorder is always kept ready (35 MB): its load
  is what lost the first words (section 22).

### 27. Written down while it records, one core per side (0.18.3)

A 105-minute call meant about 25 minutes of waiting after Stop (section 10's timings). Nothing
required the wait: speech that has ended can be written down while the call goes on. The
maintainer asked for it on 2026-12-06 with one limit, **one core per side**, and picked mockup A
of three (A: nothing new on screen; B: "Written down so far" in the ⋯ tooltip; C: a line under
the panel when it falls behind). Krug: nothing here asks the user to do anything.

- **`live.py`, a third child process**, starts when the capture says Recording and reads the
  growing `.partial.wav` every 2 s. One thread per side, one shared model:
  CTranslate2 `cpu_threads=1, num_workers=2` for Whisper, onnxruntime intra/inter-op 1 for
  Parakeet, numpy's maths libraries held to one thread, below normal priority as the transcriber.
  A stretch of speech is written down once it ended 2 s before the end of what is on disk.
- **The language is found during the call** with turbo on the two cores, from the loudest 30 s,
  once the sides hold 30 s of speech (or after 3 min with 5 s). Then the model for that language
  loads, as in section 10.
- **Nothing downloads during a call.** When a model is not on the PC yet (the first transcript
  ever), the helper does nothing and the transcriber does it all, as before.
- **Hand-over through files, as resuming (section 4).** After each stretch a side's live part is
  saved whole: language, model, how far it got (a 16 kHz sample position), and its lines. After
  Stop the transcriber writes down only the rest of each side, on every core, and removes the
  echo over the whole call as before. A side whose rest is silent loads no model at all. A live
  part from another model, or longer than the file, is ignored.
- **The same sample means the same moment** to both readers: the downsampler is shared
  (`transcribe.Downsampler`) and gives the same output however the input is cut. Tested.
- **The app kills the helper before it tells the capture to stop**, and when a recording is saved
  by itself (file full, a device lost). Parts are written then renamed, so a kill loses at most
  the stretch in hand. The helper opens the WAV only to read, a moment at a time, and on Windows
  with delete sharing, so it can never stop the capture renaming the file. Its parts are named
  after the recording's path and follow it when it is saved and renamed; parts of a recording
  never transcribed are dropped after two days.
- **Falling behind** is safe: a side more than 30 min behind takes no more sound (memory stays
  under about 120 MB per side) and the transcriber does the rest after Stop.
- **Measured on beta** (i5-8500, 5 min of real Norwegian speech per side with 3 s pauses, both
  sides at once, one core each): Parakeet 0.06 to 0.08 × real time, so English keeps up with
  room to spare; large-v3 2.3 to 2.7 × real time, so other languages fall behind. A side in a
  real call speaks perhaps half the time, so large-v3 gets through roughly two thirds of a call
  during it; that share is still not waited for after Stop. End to end, a 186 s English test
  call written in real time: the transcript was ready 1.0 s after Stop, against 18 s without,
  with the same words (a few commas became full stops: each stretch is read alone, not in
  batches of 8).

Left: the hint (the recording's name) does not steer the Whisper lines written during the call;
Parakeet takes no hint anyway. Windows is not measured; the log says, per side, how many lines
and seconds were written down live and how long the rest took after Stop.

### 28. The app runs from one program file that keeps its path (0.19.5)

On 2026-12-07 the maintainer could not find the tray dot. Windows 11 keeps, per program file
(`HKCU\Control Panel\NotifyIconSettings`, by the resolved path), whether its tray icon shows on
the taskbar or under ^. The app ran from uv's base pythonw.exe (section 25), whose resolved path
names the Python patch version (`cpython-3.12.16-...`): to Windows each Python update is a new
program, hidden under ^ (among 35 icons on that PC), and the user's choice is lost.

- **The launcher copies the base pythonw.exe to `program\LocalRecorder.exe`** in the app's folder,
  with the DLLs beside it (python312.dll, python3.dll for PySide6, the VC runtime), and starts the
  app from it with `__PYVENV_LAUNCHER__` as before; Python finds its library through pyvenv.cfg's
  home. The same size and date as the base files means unchanged (copy keeps the date), so a
  start reads nothing (comparing the bytes took 0.3 s). If the copy cannot be made (it is
  running), the base Python starts, as before.
- **Helpers still start the base Python**, found from `sys.base_prefix`: there is none beside the
  copy, and the env's redirector would bring back two processes per helper.
- Uninstall moves the app's folder, so the copy goes with it.
- Not done: showing the icon on the taskbar ourselves (writing `IsPromoted`). The maintainer's
  choice: the user decides once, and Windows keeps it.

### 29. On Windows the first start opens a page, not slides in the console (0.19.6)

The Windows launcher redrew the console each second (`cls`) to show the slides while uv got
Python and the libraries, and it blinked (issue 5, 2026-12-07).

- **`docs/welcome.html`**, opened in the browser: three short animations, one per slide but
  the first, named as the slide, drawn from parts of the app (the panel, the summary, search)
  with a pointer that clicks and a few words in bubbles. A slideshow of the README's
  screenshots came first; the maintainer found it too much to read (2026-12-08) and asked for
  GroupToDo's What's new animations, whose player (newsStage, newsPlay, newsSteps) is copied
  in, cut down. The first slide, the why, made no sense before anything was shown: the summary
  scene shows the to-dos and waiting-fors instead.
- **The flow**: the first screen has one button, Play. Next, big and blue with the next one's
  name, shows once a scene has played to its end, and plays the next at once. After a round
  the last frame fades and Play comes back in its place, grey, as Play again. (A blue Play
  again beside Next told the user to replay, not to go on.) Bookmark shows no shortcut key.
  The last ends in Done, which asks "See it all again?": From the start, or No, thanks, which
  closes the tab where the browser allows it. Static, because no Python is there yet to build
  it; firststart.txt stays the source for Help and the Linux launcher, and a test checks the
  animations carry its titles.
- **When**: the first start of each version, kept in `welcome.seen`. So a new user sees it, and
  so does everyone once after an update (the maintainer's choice). The `toggle` shortcut never opens it.
- **Its address** (a `file:///` link, spaces as %20) is printed on every start, to see it again.
- **The console** shows one line, rewritten in place with a carriage return (from `copy /z` of
  cmd.exe: on the app's own file it fails in OneDrive): spinner, step, minutes.
- Not done: Linux keeps its slides in the terminal (Windows only for now).

### 30. One click records a call (0.19.7)

Two clicks (Tell others, then They agreed: Record, section 22) were one more than a call needs:
the user tells the others out loud as often as in the chat. The maintainer asked (2026-12-08)
for one click and a copy button. Of three mockups (Copy as a second button; the notice on a
second row; a ⧉ icon by the words) C was picked, with the words "Say you're recording":

    ○ Call in Teams   Say you're recording ⧉   [They agreed: Record]  ×

- **The words are the instruction, the button is the yes.** ⧉ copies the notice (its tooltip
  shows it); saying it out loud needs no click. × (or Hide) still says no.
- **Record when not in a call** asks the same way, so the idle button is Record again: Record,
  then They agreed: Record. The shortcut does the same. Still two clicks by hand, as before.

### 31. Voices on the other side, named once (0.22.0)

Section 1 keeps two channels instead of speaker detection, and that stays: Me is the
microphone, never guessed. What the channels cannot say is who on the other side spoke. The
maintainer asked for it (2026-12-10), and of three mockups (A numbered heads named by click,
B names shown with a Voices list in Settings, C a question after every call) B was picked:

    00:15  Anna  We're about 10 % over.     known voice, named by the app
    00:19  ?  2  Mostly travel.             unknown: click to name
    Settings > Voices:  Anna [Forget]   Lars [Forget]

- **Only Others is split, after the echo is out.** `voices.label` runs on the transcriber's
  rows once `remove_echo` (which needs Others as one side) is done. Each Others line gets a
  print from up to 20 s of its audio; lines are grouped by average likeness (SAME 0.35); a
  group heard under 3 s joins the closest one (one odd line is not a person); lines under 1 s
  join the closest group. Lines, not a separate segmenter: the transcript already splits where
  words pause, so a line is nearly always one person, and the voice lands on the same line the
  user reads.
- **Wespeaker ResNet34 on onnxruntime, features in numpy.** One 26 MB ONNX file, pinned to a
  commit and SHA-256 checked, fetched like the speech models. sherpa-onnx and pyannote were
  the alternatives: sherpa-onnx ships its own onnxruntime (two in one process; on Windows the
  DLL names clash), pyannote needs torch (section 5). Kaldi's fbank is 30 lines of numpy and
  matches kaldi-native-fbank to 0.0004.
- **Measured** on four LibriVox readers (clean speech, not a call codec): 4 s clips of one
  person score 0.57 and up, two people 0.22 and below. A 10-minute three-reader call: every
  line to the right voice, 11 s on 4 threads; named again on a second pass. Real calls will be
  noisier; SAME and KNOWN (0.55) are the two numbers to move.
- **Names, not audio, are kept.** `voices.json` in the app folder holds up to 10 prints per
  name; `<recording>.voices` holds one print per voice of that call, so naming later needs no
  audio and follows a rename. Forget (Settings, on Save) drops a name. The log says how many
  voices, never a name.
- **Telling voices apart is extra.** No internet the first time or a bad model: the
  transcript comes with Others, as before. Old transcripts keep Others; Transcribe again
  splits them. Others itself is not clickable: it has no print to learn from.
- **Files say "Voice 2"; the window says "? 2".** The .txt, the summary and the AI read a
  word; the window shows that it is not known yet.

## Similar projects (researched 2026-12-02)

| Project | Platforms | Capture | Speech | Take-away |
| --- | --- | --- | --- | --- |
| [TueJon/meetingrec](https://github.com/TueJon/meetingrec) | Linux/PipeWire | one GStreamer pipeline, mic + monitor as two tracks; `--app` links one app's streams to a private sink | faster-whisper per track, pyannote on remote track | Closest to this app. Same two-track idea, and the same echo-dropping rule. The per-app private sink is the best answer to "music from another app lands in Others". Worth borrowing later. |
| [nearbycoder/waxseal](https://github.com/nearbycoder/waxseal) | Win/Mac/Linux, Rust | mic and output on separate channels | whisper.cpp, local llama summaries | Confirms the channel design; heavier (Rust + LLM). |
| [alesloa/meetvox](https://github.com/alesloa/meetvox) | Win/Mac | mic L / system R, 30 s WAV chunks | whisper.cpp | Chunked files are another crash-safety approach; ours patches the header each second instead. |
| [peteonrails/hushnote](https://github.com/peteonrails/hushnote) | Linux | shell scripts | faster-whisper + Ollama | Script-level; no UI. |
| [Zackriya-Solutions/meetily](https://github.com/Zackriya-Solutions/meetily) (33k★) | Win/Mac, Linux from source | mixed | Whisper/Parakeet + LLM summaries | The big one. Mixes the sides and then guesses speakers, which is the weakness this app avoids. |
| [ObscureAintSecure/TalkTrack](https://github.com/ObscureAintSecure/TalkTrack) | Windows | WASAPI loopback | faster-whisper + pyannote | Labels You/Remote by comparing energy between tracks. A two-channel file makes that unnecessary. |

None of them is a drop-in replacement: either Linux-only, Mac-first, or built around cloud or
LLM summaries. The ideas worth taking later are meetingrec's **per-app capture sink** and its
**voiceprints for naming remote speakers**.
