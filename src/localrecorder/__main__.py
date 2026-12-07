"""localrecorder            start the app (or show the running one)
localrecorder toggle     start or stop recording in the running app (for a global shortcut)
localrecorder mark       bookmark this moment in the recording being made
localrecorder transcribe <recording.wav>   write its transcript, without the app"""
import sys


def main(argv=None):
    """The launcher's window waits for the app's window: whatever does not start the app
    tells it at once that there is none to wait for."""
    argv = sys.argv[1:] if argv is None else argv
    try:
        return _main(argv)
    finally:
        from .paths import tell_launcher
        tell_launcher()   # the app said it when its window showed: then this does nothing


def _main(argv):
    cmd = argv[0] if argv else ""
    from . import instance
    if cmd in ("-h", "--help"):
        print(__doc__)
        return 0
    if cmd == "toggle":
        if instance.send("toggle"):
            return 0
        # Not running: start it; the shortcut then starts a recording.
        return _run(start_recording=True)
    if cmd == "mark":
        return 0 if instance.send("mark") else 1
    if cmd == "transcribe":
        return _transcribe_cli(argv[1:])
    if cmd:
        print(__doc__)
        return 2
    if instance.send("show"):
        return 0
    return _run()


def _run(start_recording=False):
    # PySide6 loads zipfile and shutil, which load bz2 and lzma: two libraries this process never
    # uses (it reads no .bz2 or .xz archive), and a quarter of a second of the start on Windows.
    # Hidden while the app loads; anything that imports them later gets them as usual.
    hidden = [m for m in ("bz2", "lzma") if m not in sys.modules] if sys.platform == "win32" else []
    sys.modules.update(dict.fromkeys(hidden))
    try:
        from . import app
    finally:
        for m in hidden:
            if sys.modules.get(m, 0) is None:
                del sys.modules[m]
    return app.run(start_recording)


def _transcribe_cli(args):
    import json
    import subprocess
    from pathlib import Path
    from . import transcript
    if not args:
        print("localrecorder transcribe <recording.wav>")
        return 2
    wav = Path(args[0]).resolve()
    tsv = wav.with_suffix(".tsv.tmp")
    p = subprocess.Popen([sys.executable, "-m", "localrecorder.transcribe", str(wav), str(tsv)], stdout=subprocess.PIPE, text=True)
    done = False
    for line in p.stdout:
        msg = json.loads(line)
        if msg.get("state") == "Done":
            done = True
        print("\r%-70s" % ("%s %s%% %s" % (msg.get("state"), msg.get("percent", ""), msg.get("download") or msg.get("detail", ""))), end="", flush=True)
    p.wait()
    print()
    if done:
        print(transcript.write(wav, tsv))
        tsv.unlink(missing_ok=True)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
