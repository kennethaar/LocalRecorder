# Local Recorder

Your calls never leave your PC. Record them, and get a summary with your to-dos, what you wait
for and the moments you bookmarked, all made on your PC: no cloud, no account. The whole
transcript too.

For Windows and Linux. Works with any call app: Teams, Zoom, Meet, Slack, Discord, and others.

![The summary of a call, with the to-dos](docs/summary.png)

## Use it

1. Join a call: recording starts by itself, and the panel shows it. **Discard** if you do not
   want it. Or press **Ctrl+Alt+R**, or **Record** on the panel.
2. Press it again, or **Stop**.
3. The summary opens when it is ready: what the meeting was about, your to-dos and what you
   wait for, ticked off as you go, and your bookmarks. The transcript is beside it. Click a
   to-do's time, or any line, to hear the call from there.

![The panel while recording](docs/panel.png)

- **Me** is your microphone, **Others** is the call. In a call it records only the call app,
  so music and notification sounds stay out. Wrong device? **Settings**.
- **Bookmark** on the panel (or Ctrl+Alt+M) keeps a moment you need. The notes list it, and
  the transcript shows it on the timeline.
- Ctrl+Alt+R and Ctrl+Alt+M work on Windows and Linux, unless another app holds them (such
  as the old MeetingRecorder). Then the buttons on the panel do the same.
- **Search** in the tray menu finds words in every transcript, and lines that mean the same:
  *doctor* finds "emails from the hospital", in any language.
- **Copy as email**, above the notes, copies the summary and to-dos. Its arrow picks GroupToDo,
  Logseq or Obsidian instead, and the button says so from then on: **Copy for Logseq**.
- **Copy transcript**, above the transcript, copies all of it, to paste anywhere.

![The transcript, with a bookmark and the to-dos tagged](docs/transcript.png)

Your own voice and the others' are recorded on separate sides, so the to-dos know who promised
what, and the transcript who said what. No guessing between speakers.

## Ask first

Recording a call without telling the others is against the law in many places, and impolite
everywhere. Each recording starts with a banner on the panel, *Tell others you're
recording.* **Copy notice** copies a short notice to paste in the meeting chat; × closes the
banner. **Copy notice** in the menu (⋯) copies it again. Change the notice in Settings. It comes in English, Swedish, Norwegian, Danish,
Finnish, Icelandic, Estonian, Latvian, Lithuanian and German; for any other language your
calls are in, the local AI writes one. The app copies the one in your calls' language. Asking
is still your job.

## Words used

| Word | What it means |
| --- | --- |
| **Panel** | The slim window that shows a recording: the time, a meter per side, Bookmark and Stop. |
| **Me** | Your microphone. The right side of the recording. |
| **Others** | The call: what your speakers play, or only the call app. The left side. |
| **Bookmark** | A moment you marked while recording. The summary lists it; the transcript shows it on the timeline. |
| **Notice** | The short text **Copy notice** copies, to tell the others in the meeting chat that you record. |
| **Discard** | Throws away a recording that started by itself for a call you did not want recorded. |
| **Summary** | What the meeting was about, written on your PC after the call. |
| **To-do** | Something you promised to do. Tick it off in the summary. |
| **Waiting for** | Something someone else promised you. |
| **Transcript** | Every word of the call: who said it, and when. Saved as `.txt` and `.srt`. |

## Install

Download this folder (**Code > Download ZIP** above, then unzip it), and run:

- **Windows:** `localrecorder.cmd`
- **Linux:** `./localrecorder`

No admin rights are needed, and nothing is installed system-wide. The first start fetches a
private Python and the app's libraries, which takes a few minutes; the window shows what the
app does while you wait. The first transcript downloads the speech model.

**You need:**

- Windows 10 or 11, or Linux with PipeWire or PulseAudio.
- About 5 GB of free disk for the app and models (English uses a speech model of 1.6 GB, other
  languages a second of 2.9 GB), plus about 700 MB per hour of recording until it is transcribed,
  then about 30 MB.
- Nothing else. Without a tray (as on GNOME), the menu is on the panel (⋯).

Tested on Windows 11 and on Linux with KDE Plasma.

## What leaves your PC

Your recordings, transcripts and summaries never do. Transcribing, summaries and search run on
your PC, which is why they take a while. The app goes online only to:

- download uv, Python and the app's libraries on the first start (from GitHub and PyPI),
- download the speech, search and summary models once (from Hugging Face),
- download llama.cpp, which writes the summaries, once (from its GitHub releases, checked
  against its published checksum),
- ask GitHub once a week if there is a new version.

## Where things are

| What | Windows | Linux |
| --- | --- | --- |
| Recordings and transcripts | `Documents\Meeting Recordings` (change it in Settings) | `~/Documents/Meeting Recordings` |
| Settings, log, search index, llama.cpp | `%LOCALAPPDATA%\LocalRecorder` | `~/.local/share/localrecorder` |
| Speech, search and summary models | `%USERPROFILE%\.cache\huggingface` | `~/.cache/huggingface` |

Something wrong? Click **Settings > Copy for a bug report** and paste it in a new issue on
GitHub. It is the app's log without names, paths or words from your calls; a glance before you
send it does no harm.

## Uninstall

**Uninstall...** in the app's menu moves the app, its settings and, if you leave it ticked, its
models to the Recycle Bin (the Trash on Linux), so you can still get them back. Your recordings
stay where they are.

## Coming as plugins

- **Speaker names:** "Others 1" and "Others 2" in a group call, which you can rename.
- **GPU speed:** transcripts several times faster on an NVIDIA graphics card.

## License

[GPL-3.0](LICENSE). You may use, change and share it; a changed version you share must stay
open under the same license.

## Help translate

The notice **Copy notice** copies comes built in for the languages in
[notices.txt](src/localrecorder/notices.txt), one line each: `code|text`. To add your language
or fix one, change that line and open a pull request. No code needed.

## For developers

    uv sync --extra transcribe
    uv run python -m pytest -q

See [DESIGN.md](DESIGN.md) for why it is built this way, [CHANGELOG.md](CHANGELOG.md) for what
changed, and [CLAUDE.md](CLAUDE.md) for the working rules.
