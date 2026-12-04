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

### 13. In a call, Others is only the call app (0.7.0)

Music, YouTube and notification sounds landed in Others and in the transcript. When a call is
found, `callaudio.py` records only that app; started by hand or where the app cannot be singled
out, the speakers as before. No setting; the panel says "Teams only" (mockup A, 2026-12-03).

- **Windows:** process loopback through ctypes, no new library. Measured on 2026-12-03: it hears
  a process and its direct children, not grandchildren, and two captures covering one process
  both hear it. So every other generation of the app's tree is a target: each sound once, none
  twice. Teams plays from msedgewebview2.exe two generations below ms-teams.exe. New processes
  are picked up by a 2-second scan.
- **Linux:** `parec --monitor-stream` per playback stream of the app. Nothing is rerouted, so
  the call sounds as before; a null sink with a loopback was the alternative and would add
  latency to the live call and leave routing behind after a crash. Each parec is one more
  device feed, paced by the PC clock like any speaker (section 3's concern was stitching
  separate recordings, not this). **Not yet tested on a Linux machine.**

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
