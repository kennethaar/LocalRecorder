# Local Recorder

Record your calls. Get a transcript and a summary with your to-dos. Your calls never leave your PC.

For Windows and Linux. Works with any call app: Teams, Zoom, Meet, Slack, Discord, and others.

![The transcript window](docs/transcript.png)

## Use it

1. Join a call: recording starts by itself, and the panel shows it. **Discard** if you do not
   want it. Or press **Ctrl+Alt+R**, or **Start recording** on the panel.
2. Press it again, or **Stop**.
3. The transcript is written for you and opens on its **Summary** when it is ready: what the
   meeting was about, the to-dos and what you wait for, ticked off as you go. Click any line,
   or a to-do's time, to hear the call from there.

![The panel while recording](docs/panel.png)

- **Me** is your microphone, **Others** is the call. In a call it records only the call app,
  so music and notification sounds stay out. Wrong device? **Settings**.
- **Mark this** on the panel (or Ctrl+Alt+M on Linux) marks a moment you need. The transcript
  shows it, and jumps between marks.
- **Search** in the tray menu finds words in every transcript, and lines that mean the same:
  *doctor* finds "emails from the hospital", in any language.
- **Copy text** in a transcript copies all of it, to paste anywhere.

Your own voice and the others' are recorded on separate sides, so the transcript always knows
who said what. No guessing between speakers.

## Ask first

Recording a call without telling the others is against the law in many places, and impolite
everywhere. The app does not tell them for you: click **Tell the others** on the panel, and it
copies a short note to paste in the meeting chat. Asking is your job.

## Install

Download this folder (**Code > Download ZIP** above, then unzip it), and run:

- **Windows:** `localrecorder.cmd`
- **Linux:** `./localrecorder`

No admin rights are needed, and nothing is installed system-wide. The first start fetches a
private Python and the app's libraries; the first transcript downloads the speech model.

**You need:**

- Windows 10 or 11, or Linux with PipeWire or PulseAudio.
- About 5 GB of free disk for the app and models (English uses a speech model of 1.6 GB, other
  languages a second of 2.9 GB), plus about 700 MB per hour of recording until it is transcribed,
  then about 30 MB.
- A tray. On GNOME (Ubuntu, Fedora), install the
  [AppIndicator extension](https://extensions.gnome.org/extension/615/appindicator-support/)
  for a tray icon. Without one, the menu is on the panel (☰).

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

Something wrong? Open an issue on GitHub and attach `localrecorder.log` from the second row
(**Settings > Open log file**). Read it first: it names your files and devices.

## Uninstall

Exit the app from its menu. Then delete:

1. this folder,
2. the settings folder from the table above,
3. the models in the Hugging Face folder (`models--mobiuslabsgmbh--faster-whisper-large-v3-turbo`,
   `models--Systran--faster-whisper-large-v3`, `models--istupakov--parakeet-tdt-0.6b-v2-onnx`,
   `models--Xenova--paraphrase-multilingual-MiniLM-L12-v2` and
   `models--unsloth--Qwen3-4B-Instruct-2507-GGUF`), if nothing else uses them,
4. on Linux: `~/.config/autostart/localrecorder.desktop` and
   `~/.local/share/applications/localrecorder-*.desktop`.

Your recordings stay where they are until you delete them.

## Coming as plugins

- **Speaker names:** "Others 1" and "Others 2" in a group call, which you can rename.
- **GPU speed:** transcripts several times faster on an NVIDIA graphics card.

## License

[GPL-3.0](LICENSE). You may use, change and share it; a changed version you share must stay
open under the same license.

## For developers

    uv sync --extra transcribe
    uv run python -m pytest -q

See [DESIGN.md](DESIGN.md) for why it is built this way, [CHANGELOG.md](CHANGELOG.md) for what
changed, and [CLAUDE.md](CLAUDE.md) for the working rules.
