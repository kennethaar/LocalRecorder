# Changelog

## 0.22.0 - 2026-12-10

- Voices: the people on the other side each get their own heading in the transcript. A voice
  not yet named shows as ? 2; click it to name it, and later calls give that voice its name.
- Voices: Settings lists the names you gave, each with Forget. The app keeps a voiceprint
  (numbers, not sound) per name, on this PC only.
- Voices: the first transcript downloads a 26 MB voice model, checked before use. Without it the
  transcript comes as before, with Others.
- Summary: to-dos and waiting-fors say who, by name, once a voice is named.

## 0.21.1 - 2026-12-10

- Transcripts: lines Whisper makes up over silence are left out, such as the subtitle credit
  "Teksting av Nicolai Winther", Amara.org credits, and unsure text where it heard no speech.

## 0.21.0 - 2026-12-09

- Your notes: after Stop, + Your notes pastes your own notes from the call, and the summary and
  to-dos use them for names, numbers and what mattered. The summary waits while the box is
  open. Later, the same link by the summary writes a new one with them. Kept beside the
  recording as <name>.mynotes; up to 3,000 characters are read.

## 0.20.0 - 2026-12-09

- Names and words: a list in Settings of names and words your calls use. Transcripts spell
  them that way, while recording and after Stop, and so do the summary and to-dos. English
  calls' transcripts are not helped: their speech model takes no list. Too long a list says so:
  the speech model reads about 400 characters.

## 0.19.9 - 2026-12-08

- First start: the animation shows the panel as it asks now: say you're recording or copy the
  notice with ⧉, then They agreed: Record. It showed the Tell others button, which is gone.
- Words: recording without telling them is against the law in most places, and rude
  everywhere. The first-start page, the slides and the README say it alike.

## 0.19.8 - 2026-12-08

- Title bar: says Local Recorder once, with its version, not "Local Recorder 0.19.8 - Local
  Recorder". The About box did the same.

## 0.19.7 - 2026-12-08

- Record: one click records a call. The panel says "Say you're recording"; ⧉ beside it copies
  the notice to paste in the chat, and They agreed: Record starts. Not in a call, the panel's
  button is Record, which asks the same way.

## 0.19.6 - 2026-12-08

- First start on Windows: three short animations in your browser show how to use the app, as
  GroupToDo shows what is new: Play, then Next. They replace the slides in the window, which blinked. It opens once per new version, and the window shows its
  address every time, to see it again. The window itself shows one line that says it still works.

## 0.19.5 - 2026-12-08

- Tray: once you choose to show the red dot on the taskbar, Windows keeps it there. Windows
  remembers that choice per program, and the app ran from uv's Python, a new program to Windows
  after each Python update, so the dot went back under ^ among the hidden icons. The app now
  runs from one program that keeps its place, LocalRecorder.exe in the app's folder.

## 0.19.4 - 2026-12-07

- Transcripts: a recording the speech engine crashed on is written down after all. On a 53-minute
  Teams call it crashed every time (exit -1073741571) with 8 pieces of speech at once on 14
  threads. Now the app starts it again by itself, with 4 pieces and then 1, and only says
  Transcription failed if that fails too. Nothing new on screen.

## 0.19.3 - 2026-12-07

- Transcripts: written down while the call goes on (0.18.3, made beside 0.19) is in this version too.

## 0.19.2 - 2026-12-07

- Recording: in a call, Others is your speakers again, not only the call app. Windows cannot
  record Teams' call sound on its own, so a 53-minute Teams call kept only silence on the Others
  side. Sound you play for the meeting from another app is now recorded too.

## 0.19.1 - 2026-12-07

- Recording: it works on a PC whose user name or recordings folder has æ, ø or å. The helper
  read the folder's name in the Windows code page (Bjørnar became BjÃ¸rnar), so every recording
  failed before it started. Nothing was lost.

## 0.19.0 - 2026-12-06

- Version: every window's title bar, the panel's title line and the start window say which
  version runs.
- Windows: starts with the computer. The first start turns it on; Settings can turn it off, and
  Uninstall removes it.
- Start: the start window stays until the app's window shows, so there is no gap between them.
- Recording window: it stays open after the transcript, says Writing summary, then Summary ready
  with Open summary. Before, it closed and nothing showed until the summary was done.
- Transcript window: Recordings ▾ beside ⋯ lists the newest recordings to switch to, and All
  recordings... for the rest.
- Settings: Keep the AI loaded. The next transcript and summary start sooner (a second
  transcript took 14 s instead of 40 s), but about 6 GB of memory stays in use. Off by default.
- README: what the app needs in memory, with and without the AI kept loaded.

## 0.18.3 - 2026-12-06

- Transcripts: speech is written down while the call goes on, on one core for Others and one for
  Me, so the transcript is ready soon after Stop. Nothing new on screen.
- Transcripts: a side already written down during the call loads no speech model after Stop.
- Calls: nothing is downloaded while recording; the first transcript ever is still made after Stop.

## 0.18.2 - 2026-12-06

- Playback: a transcript opened while its recording was being shrunk to M4A plays again. It
  still asked for the WAV, which was gone, so Play was silent.

## 0.18.1 - 2026-12-06

- Windows: each helper starts as one process, not two (the env's redirector, then Python):
  about half a second sooner on a quiet PC, more on a busy one.
- Windows: every window shows whole on its screen, title bar and buttons included, measured as
  Windows draws it. A transcript window could open where Minimize was out of reach.
- Windows: a transcript opened from Summary ready, or from Recordings, comes in front of other
  windows and has the focus.

## 0.18.0 - 2026-12-06

- Windows: the panel, the recording window and the transcript answer at once. The app no longer
  loads the slow libraries itself; a helper, started with the app, plays recordings, searches by
  meaning, lists the sound devices and checks for updates.
- Windows: starting a helper (recorder, transcriber, summary, M4A) never holds the window. On a
  PC whose virus scanner checks each new program, that took up to 10 seconds.
- Summary ready: a click opens the transcript in front of other windows.

## 0.17.7 - 2026-12-06

- Recording: the recorder loads with the app and again after each recording, so They agreed:
  Record no longer waits seconds for it to load.
- Log: says how long Loading the recorder... showed before it recorded (Recording ... s after Start).

## 0.17.6 - 2026-12-06

- Recordings: typing in the search box never holds the window. Transcripts are read on their own
  thread, only the latest words typed are shown, and a long list is drawn a little at a time.
- Search: a repeat search reads nothing again and skips meetings without every word at once.
- Calls: asking the sound system whether a call is on runs off the window thread, so a slow or
  stuck sound system no longer freezes the panel every 2 seconds.
- Panel: says Loading the recorder... while the recorder loads, in place of Starting...
- Recordings: a search that takes a moment says Searching... until the lines show.
- Log: each time the window thread was busy for more than a quarter of a second, the log says
  for how long and where, so Copy report shows what to make faster next.

## 0.17.5 - 2026-12-05

- Recording: starts the instant you click They agreed: Record. The microphone and speakers open
  while the panel asks, and what they hear before the click is thrown away, never written.
- Summary: a notification, Summary ready, offers it; a click opens it. Nothing opens by itself
  when the transcript is done, and Transcript ready shows only when no summary could be written.
- Recording window: other windows may cover it, except while recording.

## 0.17.4 - 2026-12-05

- Recording: a microphone Windows shares in plain float format, as the Live! Cam Sync webcam's
  is, records; it failed with "The microphone did not start".
- Notifications: say Local Recorder with the red dot above them on Windows, not Python, and
  name the app once.

## 0.17.3 - 2026-12-05

- Panel: opens by the tray each time, not where it was last left, which could be the middle
  of the screen.
- Panel: other windows may cover it while it waits; it stays on top only while it asks or
  records.
- Panel: the title line is a shade off the rest, as a title bar is.

## 0.17.2 - 2026-12-05

- Panel: Local Recorder on a line of its own at the top, with Hide beside it; without a title
  bar it showed no name.

## 0.17.1 - 2026-12-05

- Transcript: a green ⧗ under the timeline for each waiting-for, beside the to-dos' ✓; hover
  says it, click plays it.

## 0.17.0 - 2026-12-05

- Transcript: Bookmark beside the time bookmarks the line playing, after the call too.
  Right-click a bookmark row: Remove bookmark.
- Transcript: select lines, right-click, Highlight. The lines turn amber, an amber band shows on
  the timeline (drag an end to move it a line), and the local AI names what was talked about.
  Highlights are listed in the notes; Remove highlight is on the right-click menu.
- Transcript: a green ✓ under the timeline for each to-do; hover says it, click plays it.
- Recordings: one window lists every recording by day, and typing searches all transcripts.
  The menu's Search and Recordings submenu are gone.
- Settings: Uninstall moved here, at the bottom under Remove the app; not while recording.

## 0.16.5 - 2026-12-05

- Recording window: opens in the corner by the tray, not where the panel was, which could be
  the middle of the screen.
- Log: says when the recording window has shown, so a slow one can be timed.

## 0.16.4 - 2026-12-05

- Recording window: opens inside the screen; it showed below the edge for a moment and then
  jumped up, and did again when it grew to show the progress.
- Recording window: can be minimised, and is in the taskbar so it can be found again.
- Recording window: Show in folder is gone; the transcript window's menu still has it.
- Panel: without a tray, it is now really in the Windows taskbar, so minimising it no longer
  loses it.

## 0.16.3 - 2026-12-05

- Words: each thing is said once, where it is needed (Krug). Why to ask first is on the Tell
  others slide and in README step 2; the Ask first slide, Help row and README section are gone.
- Slides: the first slide names what you get, then "On your PC: no cloud, no account" once; the
  third no longer repeats the list.
- Help: three rows, Record, Read and Find. Copy notice is in the menu, which says what it does.
- Welcome: no longer says it records only after they agree; the panel asks.
- README: step 4 and Private no longer repeat the intro; Bookmark is told in step 3 only; the
  glossary keeps the app's own words: Me, Others, To-do and Waiting for.

## 0.16.2 - 2026-12-05

- README: the pictures come in the order you meet them: the panel asking, They agreed,
  recording, then the summary. Each step has its own picture.
- README: the pictures are twice as sharp; docs/screenshots.py renders them at 2x whatever the
  screen's scaling.

## 0.16.1 - 2026-12-05

- Panel: two clicks record. The button is Tell others when not recording; it copies the notice,
  then They agreed: Record starts. Record as a first step is gone.
- Recording: a Stop soon after They agreed: Record saved nothing, as the recorder took up to 13 s
  to start. It now loads while the panel asks, and starts at once.
- Menu: Start recording keeps its name while the panel asks, as before 0.16.0.
- README: a new opening on what you get, all made on your PC; How to use starts with telling
  the others, and one picture shows both steps of asking first.

## 0.16.0 - 2026-12-05

- Ask first: nothing records until you say the others agreed. When a call starts, or you
  press Record, the panel shows Tell others (it copies the notice), then They agreed: Record;
  × records nothing.
- Panel: the banner shown during a recording and Discard are gone; the yes comes first now.
- Words: "Your calls, summarized and written down. On your PC only." opens the README, the
  first slide, Help and the welcome window.
- Settings: "Ask to record when a call starts", since a call now asks instead of recording.
- Tests: the Linux launcher test reads the first slide's title from the slides file; it still
  looked for the old title and failed on Linux.

## 0.15.1 - 2026-12-05

- Exit: the app closes at once, also while it readies a transcript for search by meaning (it
  could wait a minute or more after a transcript was opened). The indexing goes on at the next start.
- Exit: open transcript windows close and stop playing first.
- README: for everyday users, in plain words; the technical details moved to TECHNICAL.md.
- README: new pictures of the panel and of the summary beside the transcript, made by
  docs/screenshots.py from the real windows.

## 0.15.0 - 2026-12-05

- Panel: Announce recording is gone from the row; the banner under it does that job. While
  recording the row is the time, the meters, Bookmark, Stop and ⋯.
- Panel: the banner says "Tell others you're recording." with Copy notice and × (was Copy note
  and Not now).
- Menu: Copy notice is in the ⋯ and tray menu, to copy it again after the banner, or before a call.
- Notice: built in for English, Swedish, Norwegian, Danish, Finnish, Icelandic, Estonian,
  Latvian, Lithuanian and German. The local AI writes it only for other languages.
- Notice: the built-in ones are in notices.txt, one line per language, so a translation is a
  one-line pull request. The README says how.
- Words: the README has a glossary of the words the app uses.
- Help: the About box says Copy notice is on the banner and in the menu.

## 0.14.0 - 2026-12-05

- Announcement: every recording starts with a banner on the panel, "Tell the others you're
  recording.", with Copy note and Not now. It stays until you pick one; a new part of the same
  session does not ask again.
- Announcement: Settings has the note to change, in each language. Write it with local AI
  translates the English note on this PC.
- Announcement: the note copied is in the language most of your last calls were in, or your
  computer's language before the first call. A call in a language with no note yet gets one,
  written by the local AI right after that call's summary.

## 0.13.0 - 2026-12-05

- Uninstall: Uninstall... in the menu moves the app, its settings and (if ticked) its models to
  the Recycle Bin or Trash. Nothing is deleted outright, and the recordings stay.
- Shortcuts: Ctrl+Alt+R and Ctrl+Alt+M now work on Windows too. A key another app holds is
  left out of the screens instead of shown and not working.
- Settings: Change... beside the shortcut shows only on KDE, where it opens the page to change it.
- Bug report: Copy for a bug report, in Settings beside Open log file, copies the log without
  names, paths or words from your calls.
- Copy notes: the button says what it copies, Copy as email or Copy for Logseq, in every open
  transcript.
- Words: the first-start slides, Help, the welcome and the README lead with your calls never
  leaving your PC, then the summary, to-dos, waiting-fors and bookmarks; the transcript last.

## 0.12.0 - 2026-12-05

- Start: the panel shows in about 2 seconds instead of 4 to 5. The launcher starts the app's
  Python directly, skips uv when nothing changed, and the libraries for playing and summaries
  load in the background once the panel shows.
- Transcript: a 2-hour call opens in under half a second instead of 5 to 8. The transcript is
  one text, not a label per line, and the recording's length is read from its header.
- Transcript: text can be selected and copied; a click (not a drag) still plays the line.
- Panel: with a tray it has no X but Hide, whose tooltip says the app keeps running in the
  tray. Each time it is hidden, a note by the clock says where it went.
- Notes: Bookmarks, after To do and Waiting for and before Topics: each one's time and first
  words; a click plays from it.
- Summarize again: in the transcript's ⋯ menu. It asks first, then writes a new summary and
  to-dos.

## 0.11.0 - 2026-12-05

- Transcript: the notes sit beside the transcript, or on top of it on a narrow window. The
  Summary tab is gone.
- Copy: Copy notes sits above the notes, Copy transcript above the transcript.
- Transcript: Show in folder, Show text file and Transcribe again are behind the ⋯ button.
- Panel: one slim row. The time, the meters, Announce recording, Bookmark and Stop, with icons;
  a call starting or ending says so in the meters' place. The shortcuts are tooltips.
- Panel: the ⋯ button holds the menu, with or without a tray; Rename is there while recording.
- Bookmark: Mark this is now Bookmark, with a bookmark icon on the panel, the timeline and the
  transcript. Recordings already saved keep their bookmarks.
- Announce recording: Tell the others is now Announce recording; once clicked it says
  Announced and copies the note again.

## 0.10.0 - 2026-12-04

- First start: while it gets Python and the libraries, the terminal shows slides. First why
  (be in the meeting, not in your notes: a private summary and to-dos, made on this PC), then
  how: it starts by itself, what it writes, finding things again, asking first. A spinner, the
  step and a clock show it is still working.
- Help: much shorter. The why from the first slide, then four rows: Record, Read, Find, Ask first.
- Copy notes: a button. It copies an email ("Here are the notes from the meeting ..."); its
  arrow picks GroupToDo, Logseq or Obsidian instead, and the choice is kept. No times.
- Titles: every window, and the first start's terminal, is titled Local Recorder.
- Recordings folder: opened from Settings (Open, beside Browse), no longer from the tray's
  Recordings menu, which now lists only recordings.
- Docs: new screenshots, with the Summary tab.

## 0.9.0 - 2026-12-04

- Summary: a transcript now opens on its Summary tab: what the meeting was about, the to-dos
  and what someone waits for (each ticked off when done, and kept), and the topics. A time
  shows that line in the transcript and plays it; the line gets a small To do tag.
- Summary: written on this PC by llama.cpp on the graphics chip (the CPU where there is none),
  about 10 minutes for a 2-hour call, after the transcript and never during a recording.
  llama.cpp (38 MB) and its model (2.5 GB) come down once, the first time.
- Summary: a to-do is kept only if its words are in the transcript, and the speaker comes from
  the transcript, not the model. Older transcripts get one with Write summary.
- Copy notes: on the Summary tab, the summary and lists as plain text.
- Rename: the summary follows the recording, as the transcript does.

## 0.8.0 - 2026-12-04

- Marks: each mark is a ▼ over the timeline and a tick beside the transcript's scrollbar;
  hover shows its time and first words, click plays from it. The ★ Marks ▲ ▼ row is gone.
- Marks: a mark shows at the start of the line being said when it was pressed. Drag its ▼ to
  move it, a second a pixel, from line to line, or click it and press ← →. Moved marks are kept.
- English: written down by NVIDIA Parakeet, more than twice as fast as Whisper; other
  languages stay on Whisper, which still finds the language.
- Transcribe again: an M4A recording is read as fast as a WAV; a long call no longer takes
  longer to read than to write down.
- Windows launcher: first start no longer fails with "incompatible hardlinks" when the app sits
  in a OneDrive folder; uv now copies files instead of hardlinking them.

## 0.7.0 - 2026-12-03

- License: GPL-3.0-or-later.
- Others: in a call, only the call app is recorded, so music and notification sounds stay out.
  The panel says "Teams only". Where the app cannot be singled out, the speakers as before.
- Mark this: a link on the panel (and Ctrl+Alt+M on Linux) marks a moment; the transcript shows
  it and jumps between marks.
- Copy text: beside the search box in a transcript, copies all of it with times and names.
- No tray (GNOME): the menu is on the panel behind ☰, closing the panel minimises it, and
  messages go to the desktop's notifications.
- Updates: once a week the app asks GitHub for the newest version and says so once.
- Help: says what leaves the PC, explains Mark this, and names the plugins that are coming.
- Transcript: the links at the bottom stay on one line.
- Tests: the Trash test checks where the file went only on Linux; GitHub runs the tests on
  Windows and Linux.
- Docs: a README for new users, with screenshots, what leaves the PC, where files are, and how
  to uninstall; personal paths and names left out.

## 0.6.0 - 2026-12-03

- Transcript: opens by itself when it is done, in place of the recording window, so the
  Transcript ready window is gone. Not during another call; then the tray message says it.
- Transcript: Rename sits beside the name and Show in folder at the bottom, and a recording
  can be renamed while its transcript is open.
- Recordings: in the tray menu, a recording with a transcript opens the transcript directly.
- README: cut to a quarter of its length.

## 0.5.1 - 2026-12-03

- Search: a line that matches by itself is now listed under Similar even when the talk around
  it is about something else ("very expensive" now finds "Claude is crazy expensive").

## 0.5.0 - 2026-12-03

- Search: lines that mean the same as the words typed are listed after the exact matches,
  under Similar ("doctor" finds "emails from the hospital", in any language). A 135 MB model
  is downloaded once; each transcript is readied in the background.
- Recordings: once its transcript is written, a recording becomes an M4A, about 20 times
  smaller (1.2 GB to 50 MB for 105 minutes). The WAV goes only after the M4A is checked.
  Earlier transcribed recordings are shrunk too, one at a time.
- Playback: each side is evened out, so a loud microphone no longer drowns out the others.
  The recording itself is not changed.
- Transcribe: the speech model is picked from the language heard: English gets the fast
  one, any other language the full one.
- Settings: the language choice is gone (the app decides). With Only me, the speakers row is
  hidden instead of greyed out. The shortcut row shows only where the shortcut works (not
  yet on Windows), and so does the panel hint.
- Transcribe again: moved from the recording window to the transcript window, where a poor
  transcript is noticed.
- Help: says that nothing leaves your PC, so transcripts take a while.
- Tray: the first-close message is one line, Still running in the tray.

## 0.4.2 - 2026-12-03

- Transcribe: on Windows the transcriber now really runs below normal priority, so a call or
  a new recording comes first. Before, the request quietly failed.
- Transcribe: uses every core when no recording is running, half while one is.
- Settings: the language choice says English - faster or Another language - 3 times slower,
  and that writing down on this PC is private, but slower. It no longer promises a time.
- Rename: works while a recording is being transcribed; the new name is used when it is done.
- Recording window: stays inside the screen when it opens where the panel was, or grows, so
  its button is always in view.
- Install: the start window on Windows says Starting Local Recorder instead of staying blank.
- Tray: the first time the panel or the recording window is closed, a message says the app is
  still running in the tray.

## 0.4.1 - 2026-12-03

- Install: localrecorder.cmd starts the app on Windows the same way the Linux launcher does
  (gets uv, then a private Python and the libraries, no admin rights). Not yet run on Windows.

## 0.4.0 - 2026-12-02

- Record a meeting: a call starting in Teams, Zoom, Chrome, Firefox or another call app is
  recorded at once, in view on the panel with Discard. Discard moves it to the Trash. When the
  call ends, the panel says so and stops a minute later unless you click Keep going.
- Record a meeting: a recording that stops early while the call is still on starts again by
  itself, so the rest of the call is not lost.
- Settings: Automatic has Record when a call starts and Start with the computer. Both are on
  from the first start; calls are only recorded while the app runs.

## 0.3.0 - 2026-12-02

- Search: Search in the tray menu finds words in every transcript, grouped by meeting, newest
  first. Click a line to open that transcript there and hear it.
- Transcript: a search box at the top (Ctrl+F) marks the words in this meeting. Enter goes to
  the next match and moves the call there; Esc clears it.
- Tray menu: Exit always closes the app. Before, it could stay open.

## 0.2.0 - 2026-12-02

- Transcript: Open transcript shows the transcript in its own window. Click any line to hear
  the call from there; the line being played is lit and stays in view. Space plays and
  pauses. Playback waits while a recording runs, so it is not recorded too.

## 0.1.0 - 2026-12-02

- Record a meeting: Local Recorder records your calls on Linux, the speakers on the left
  channel and your microphone on the right, in the same file format as the Windows
  MeetingRecorder.
- Transcribe a recording: every recording is transcribed on this PC as soon as it is saved,
  one at a time, with Cancel always visible. A stopped transcription goes on where it stopped.
- Settings: pick the folder, Only me, the speakers and the microphone (each with a test bar),
  and the language the meetings are mostly in.
- Shortcut: Ctrl+Alt+R starts and stops a recording, set up with KDE Plasma on first start.
