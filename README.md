# Local Recorder

Record your calls on your PC, get a summary with your to-dos, what you wait for and the moments
you bookmarked. The whole transcript too. All made locally on your PC: no cloud, no account.

For Windows and Linux. Works with any call app: Teams, Zoom, Meet, Slack, Discord, and others.

## How to use

1. Confirm you have informed the others you are recording. Join a call and a small panel asks:
   click **Tell others**, and paste the notice in the meeting chat.

   <img src="docs/ask.png" width="268" alt="The panel asks: Tell others">

2. When they agree, click **They agreed: Record**. Nothing records before that. Don't want to
   record? Click **×**.

   <img src="docs/agreed.png" width="431" alt="Then: They agreed: Record">

3. While it records, **Bookmark** marks a moment you want to find again. When the call is over,
   press **Stop**.

   <img src="docs/panel.png" width="411" alt="The panel while recording: the time, Bookmark and Stop">

4. A while later the summary opens: what the meeting was about, your to-dos, what you wait for
   from others, and your bookmarks. Tick off to-dos as you go. Click a time to hear the call from
   there.

   <img src="docs/summary.png" width="1120" alt="The summary of a call beside its transcript">

Not in a call app? Click **Tell others** on the panel, or press **Ctrl+Alt+R**.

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

Recording a call without telling the others is against the law in many places. So the app
asks every time, and records only after you click **They agreed: Record**. You can change the
notice in Settings.

## Words used

| Word | What it means |
| --- | --- |
| **Panel** | The slim window that asks first, then shows the recording: the time, Bookmark and Stop. |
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

Your recordings, summaries and transcripts stay on your PC. The app goes online only to download itself and its parts the first time, and to check once a week for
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
