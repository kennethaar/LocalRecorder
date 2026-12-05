# Local Recorder

Your calls never leave your PC. Record them, and get a summary with your to-dos, what you wait
for and the moments you bookmarked. All made on your PC: no cloud, no account. The whole
transcript too.

For Windows and Linux. Works with any call app: Teams, Zoom, Meet, Slack, Discord, and others.

![The summary of a call beside its transcript](docs/summary.png)

## Use it

1. Join a call. Recording starts by itself, and a small panel shows it. Don't want it?
   **Discard**. You can also press **Ctrl+Alt+R**, or **Record** on the panel.
2. When the call is over, press **Stop** (or Ctrl+Alt+R again).
3. A while later the summary opens: what the meeting was about, your to-dos, what you wait for
   from others, and your bookmarks. Tick off to-dos as you go. Click a time to hear the call from
   there.

![The panel while recording](docs/panel.png)

- **Bookmark** (or Ctrl+Alt+M) marks a moment you want to find again.
- **Copy as email** copies the summary and to-dos, ready to send. Its arrow can copy for
  GroupToDo, Logseq or Obsidian instead.
- **Search** in the menu finds words in all your calls, and lines that mean the same:
  *doctor* finds "emails from the hospital", in any language.
- **Copy transcript** copies every word of the call.
- Wrong microphone or speakers? **Settings**.

The app hears your voice and the others' separately, so it knows who promised what, and who said
what.

## Ask first

Recording a call without telling the others is against the law in many places, and impolite
everywhere. When a recording starts, the panel says *Tell others you're recording.* Click
**Copy notice** and paste the short notice in the meeting chat. You can change the notice in
Settings. Asking is still your job.

## Words used

| Word | What it means |
| --- | --- |
| **Panel** | The slim window that shows a recording: the time, Bookmark and Stop. |
| **Me** | You, through your microphone. |
| **Others** | Everyone else on the call. |
| **Bookmark** | A moment you marked while recording. |
| **Summary** | What the meeting was about, written on your PC after the call. |
| **To-do** | Something you promised to do. |
| **Waiting for** | Something someone else promised you. |
| **Transcript** | Every word of the call: who said it, and when. |

## Install

1. Click **Code > Download ZIP** at the top of this page, and unzip it.
2. Open the folder and run **localrecorder.cmd** (Windows) or **localrecorder** (Linux).

No admin rights are needed. The first start takes a few minutes while the app gets ready; it
shows what it is doing. Your first summary takes a bit longer too.

You need Windows 10 or 11, or Linux, and about 5 GB of free disk space.

## Private

Your recordings, summaries and transcripts stay on your PC. Nothing is sent anywhere. The app
goes online only to download itself and its parts the first time, and to check once a week for
a new version.

Your recordings are in **Documents\Meeting Recordings** (you can change this in Settings).

## Something wrong?

Click **Settings > Copy for a bug report** and paste it in a new
[issue](https://github.com/kennethaar/LocalRecorder/issues). It leaves out names and the words
from your calls.

## Uninstall

Choose **Uninstall...** in the app's menu. The app moves to the Recycle Bin (the Trash on Linux),
so you can still get it back. Your recordings stay where they are.

## Coming later

- **Speaker names:** tell apart the people in a group call, and name them.
- **Faster transcripts** on a computer with an NVIDIA graphics card.

## License

Free and open source, under [GPL-3.0](LICENSE).

Technical details, translating the notice, and building the app: see
[TECHNICAL.md](TECHNICAL.md).
