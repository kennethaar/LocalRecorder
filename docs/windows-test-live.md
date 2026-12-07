# Windows test: written down while it records (0.18.3)

Built and measured on Linux only (DESIGN.md section 26). Nothing in it has run on Windows. Do these
on the Windows PC, in order, and report what each showed. The log is
`%LOCALAPPDATA%\LocalRecorder\localrecorder.log`; Copy report in the app gives the same.

1. **Tests.** `tests/test_live.py` must pass, and the whole suite as before.
2. **An English call, 3 minutes or more.** Record a real call, or play an English talk through the
   speakers while you speak. The models must already be on the PC (one transcript made before).
   In the log, while it records:
   - `[live] === Writing down while recording ...`
   - `[live] Language en after N s of speech: parakeet-tdt-0.6b-v2` (about 1.5 min in)
   - `[live] Speech model ... loaded ..., 1 thread for each of 2 sides`
3. **Stop, and time it.** After Stop the log should say, per side,
   `[transcribe] Others: N lines and S s already written down while recording`, and
   `Transcript ready` within a few seconds of Stop. Note the seconds from Stop to Transcript ready.
4. **The file is saved whole.** `[capture] Saved after ...` and no `Error finishing` or
   `WAV validation failed`. This is the Windows risk: the helper reads the WAV while the capture
   writes and renames it. It opens the file with delete sharing (`live.open_shared`) so the rename
   cannot fail; this checks that it does not.
5. **Its CPU.** In Task Manager, during the call, the live helper (a python process whose command
   line has `localrecorder.live`) uses about two cores' worth at most, at Below normal priority.
   PowerShell: `Get-CimInstance Win32_Process | ? CommandLine -match 'localrecorder.live' | select ProcessId, CommandLine`
6. **Nothing left behind.** After Stop, the same PowerShell line finds nothing. Then start a
   recording and end the app from Task Manager: the live helper must end by itself within seconds.
7. **A Norwegian call** (optional, 10 minutes or more). large-v3 on one core is slower than
   speech, so it falls behind. After Stop the log's `already written down` lines say how much it
   got through; report those and the time from Stop to Transcript ready.

Report: the `[live]`, `[transcribe]` and `[capture]` lines of each run, and any line with
`Failed` or `stopped:`.
