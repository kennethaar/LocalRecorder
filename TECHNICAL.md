# Local Recorder: technical notes

The details behind the [README](README.md): what the app needs, what it downloads, where it keeps
things, and how to build it.

## How it records

One stereo WAV per recording: left is **Others** (what your speakers play, or only the call app),
right is **Me** (your microphone). Because each side is its own channel, the transcript and the
to-dos know who said what without guessing between speakers. In a call, only the call app is
recorded, so music and notification sounds stay out.

Once transcribed, the WAV becomes an M4A (same name, same sides), about 20 times smaller. The WAV
goes only after the M4A has been checked.

Each finished call gets, beside the recording:

| File | What it holds |
| --- | --- |
| `.txt` | The transcript, as text. |
| `.srt` | The transcript with times, for the player and for subtitles. |
| `.notes` | The summary, to-dos, waiting-fors and topics, with what you ticked off. |
| `.marks` | The bookmarks. |

## Shortcuts

Ctrl+Alt+R (record and stop) and Ctrl+Alt+M (bookmark) work on Windows and Linux, unless another
app already holds them, such as the old MeetingRecorder. Then the buttons on the panel do the
same. Without a tray (as on GNOME), the menu is on the panel (⋯).

## The notice

Before every recording the panel asks first. **Tell others** copies a short notice to paste in
the meeting chat; then **They agreed: Record** starts it, and × says no. Nothing records before
that click. **Copy notice** in the menu (⋯) copies the notice again. It comes built in for
English, Swedish, Norwegian, Danish, Finnish, Icelandic, Estonian, Latvian, Lithuanian and
German. For any other language your calls are in, the local AI writes one. The app copies the one in your calls' language.

### Help translate

The built-in notices are in [notices.txt](src/localrecorder/notices.txt), one line each:
`code|text`. To add your language or fix one, change that line and open a pull request. No code
needed.

## What it needs

- Windows 10 or 11, or Linux with PipeWire or PulseAudio.
- About 5 GB of free disk for the app and models: English uses a speech model of 1.6 GB, other
  languages a second one of 2.9 GB.
- About 700 MB per hour of recording until it is transcribed, then about 30 MB.

Tested on Windows 11 and on Linux with KDE Plasma.

## Install, in detail

`localrecorder.cmd` (Windows) and `localrecorder` (Linux) fetch [uv](https://github.com/astral-sh/uv),
a private Python and the app's libraries into the app's folder on the first start. Nothing is
installed system-wide and no admin rights are needed. The first transcript downloads the speech
model.

## What goes online

Your recordings, transcripts and summaries never leave your PC. Transcribing, summaries and search
run on your PC, which is why they take a while. The app goes online only to:

- download uv, Python and the app's libraries on the first start (from GitHub and PyPI),
- download the speech, search and summary models once (from Hugging Face),
- download llama.cpp, which writes the summaries, once (from its GitHub releases, checked against
  its published checksum),
- ask GitHub once a week if there is a new version.

## Where things are

| What | Windows | Linux |
| --- | --- | --- |
| Recordings and transcripts | `Documents\Meeting Recordings` (change it in Settings) | `~/Documents/Meeting Recordings` |
| Settings, log, search index, llama.cpp | `%LOCALAPPDATA%\LocalRecorder` | `~/.local/share/localrecorder` |
| Speech, search and summary models | `%USERPROFILE%\.cache\huggingface` | `~/.cache/huggingface` |

**Settings > Copy for a bug report** copies the end of the app's log, without names, paths or
words from your calls. A glance before you send it does no harm.

## Uninstall, in detail

**Uninstall...** moves the app, its settings and, if you leave it ticked, its models to the
Recycle Bin (the Trash on Linux). Recordings stay, including any folder that holds them.

## For developers

    uv sync --extra transcribe
    uv run python -m pytest -q

The README's pictures are made from the real windows with a made-up call:

    uv run python docs/screenshots.py

See [DESIGN.md](DESIGN.md) for why it is built this way, [CHANGELOG.md](CHANGELOG.md) for what
changed, and [CLAUDE.md](CLAUDE.md) for the working rules.

## License

[GPL-3.0](LICENSE). You may use, change and share it; a changed version you share must stay open
under the same license.
