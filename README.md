# Local Recorder

Record your calls on your PC, get a summary with your to-dos, what you wait for and the moments you bookmarked. The whole transcript too. All made locally on your PC: no cloud, no account.

For Windows and Linux. Works with any call app: Teams, Zoom, Meet, Slack, Discord, and others.

## How to use

1. Join a call and a small panel asks you to say you're recording. Say it out loud, or click
   **⧉** to copy the notice and paste it in the meeting chat.

   <img src="docs/ask.png" width="268" alt="The panel asks: Tell others">

2. When they agree, click **They agreed: Record**. Nothing records before that: recording without
   telling them is against the law in most places, and rude everywhere. Don't want to record? Click **×**.

   <img src="docs/agreed.png" width="431" alt="Then: They agreed: Record">

3. While it records, **Bookmark** (or Ctrl+Alt+M) marks a moment you want to find again. When the
   call is over, press **Stop**.

   <img src="docs/panel.png" width="411" alt="The panel while recording: the time, Bookmark and Stop">

4. A while later, click **Summary ready**. Tick off to-dos as you go. Click a time to hear the call
   from there. Select lines and right-click **Highlight** to keep a part; the app names it.

   <img src="docs/summary.png" width="1120" alt="The summary of a call beside its transcript">

Not in a call app? Click **Record** on the panel, or press **Ctrl+Alt+R**.

- **Copy as email** copies the summary and to-dos, ready to send. Its arrow can copy for
  GroupToDo, Logseq or Obsidian instead.
- **Recordings** in the menu lists your calls. Type to find words in all of them, and lines that
  mean the same: *doctor* finds "emails from the hospital", in any language.
- **Copy transcript** copies every word of the call.
- Wrong microphone or speakers, or the notice in another language? **Settings**.
- Names spelled wrong? Add them in **Settings > Names and words**.
- Took notes in the call? Click **+ Your notes** after Stop and paste them: the summary uses them.
- More than one person on the other side? Each voice gets its own heading. Click **? 2** to
  name it, and later calls know that voice. **Settings > Voices** forgets a name.

The app hears your voice and the others' separately, so it knows who promised what, and who said
what.

## Words used

| Word | What it means |
| --- | --- |
| **Me** | You, through your microphone. |
| **Others** | Everyone else on the call. |
| **? 2** | A voice on the other side you have not named yet. Click it to name it. |
| **To-do** | Something you promised to do. |
| **Waiting for** | Something someone else promised you. |

## Install

1. Click **Code > Download ZIP** at the top of this page, and unzip it.
2. Open the folder and run **localrecorder.cmd** (Windows) or **localrecorder** (Linux).

No admin rights are needed. The first start takes a few minutes while the app gets ready; it
shows what it is doing. Your first summary takes a bit longer too.

You need Windows 10 or 11, or Linux, about 5 GB of free disk space, and 8 GB of memory (16 GB
if you keep the AI loaded).

### The price of staying local

The AI runs on your PC, so it uses your PC's memory. By default it loads for each transcript
and summary, and lets go when done. **Settings > Keep the AI loaded** keeps it in memory: the
next transcript and summary start sooner, but the memory stays in use.

| The app is... | Default | Keep the AI loaded |
| --- | --- | --- |
| Waiting, or recording | 0.6 GB | 6 GB |
| Writing a transcript | 1.5 to 2.5 GB | 6 GB |
| Writing a summary | 4.5 GB | 6 GB |

Measured on Windows 11 (December 2026). The summary uses the graphics chip, whose memory is
your PC's memory on most laptops.

## Private

The app goes online only to download itself and its parts the first time, and to check once a
week for a new version.

Your recordings are in **Documents\Meeting Recordings** (you can change this in Settings).

## Something wrong?

Click **Settings > Copy for a bug report** and paste it in a new
[issue](https://github.com/kennethaar/LocalRecorder/issues). It leaves out names and the words
from your calls.

## Uninstall

Open **Settings**, then **Uninstall...** at the bottom. The app moves to the Recycle Bin (the Trash on Linux),
so you can still get it back. Your recordings stay where they are.

## Coming later

- **Faster transcripts** on a computer with an NVIDIA graphics card.

## License

Free and open source, under [GPL-3.0](LICENSE).

Voices are told apart with [Wespeaker](https://github.com/wenet-e2e/wespeaker)'s ResNet34 model
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), downloaded unchanged the first time.

Technical details, translating the notice, and building the app: see
[TECHNICAL.md](TECHNICAL.md).
