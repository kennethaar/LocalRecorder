"""Uninstall: moves what the app put on this PC to the Trash (the Recycle Bin on Windows), so a
mistake can be undone. Nothing is deleted for good, and a recording is never touched: a folder
that holds the recordings is kept.

Two steps. Now, while the app runs: the start-up and shortcut files, and the models. After: the
files the running app uses (its settings folder with its Python libraries, uv's Python and
cache when the app brought uv itself, and the app's own folder). On Linux a file in use can be
moved, so the app moves them just before it exits. On Windows it cannot: a hidden PowerShell
waits for the app to exit, then sends them to the Recycle Bin."""
import base64
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import detect, paths, shortcut

# What the app downloads into the Hugging Face cache: the two Whisper models, Parakeet (English),
# the search-by-meaning model and the summary model.
MODEL_REPOS = ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "Systran/faster-whisper-large-v3",
               "istupakov/parakeet-tdt-0.6b-v2-onnx", "Xenova/paraphrase-multilingual-MiniLM-L12-v2",
               "unsloth/Qwen3-4B-Instruct-2507-GGUF")


@dataclass
class Plan:
    now: list = field(default_factory=list)     # moved while the app runs
    later: list = field(default_factory=list)   # moved once the app is done with them
    kept: list = field(default_factory=list)    # holds the recordings: left where it is


def hub_cache() -> Path:
    from huggingface_hub import constants
    return Path(constants.HF_HUB_CACHE)


def model_folders(hub: Path) -> list[Path]:
    return [p for p in (hub / ("models--" + r.replace("/", "--")) for r in MODEL_REPOS) if p.exists()]


def app_folder(folder: Path | None = None) -> Path | None:
    """The folder the user unzipped, the one with the launchers. Not a developer's git clone."""
    folder = folder or Path(__file__).resolve().parents[2]
    if (folder / "localrecorder.cmd").exists() and not (folder / ".git").exists():
        return folder
    return None


def uv_folders() -> list[Path]:
    """uv's Python and cache, when the app fetched uv itself: no uv of the user's own to share them."""
    own = paths.app_dir() / "uv" / ("uv.exe" if sys.platform == "win32" else "uv")
    if not own.exists() or shutil.which("uv"):
        return []
    found = []
    for what in (["cache", "dir"], ["python", "dir"]):
        try:
            out = subprocess.run([str(own), *what], capture_output=True, text=True, timeout=10,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        if out and Path(out).exists():
            found.append(Path(out))
    return found


def start_up_files() -> list[Path]:
    """Start with the computer, and the KDE shortcut entries."""
    files = [detect._autostart_file(), shortcut.desktop_file(shortcut.COMPONENT),
             shortcut.desktop_file(shortcut.MARK_COMPONENT)]
    return [f for f in files if f.exists()]


_REAL = object()


def plan(models: bool, recordings, hub=_REAL, app_folder=_REAL, uv=_REAL) -> Plan:
    """What Uninstall moves to the Trash. recordings: the recordings folder, never among them."""
    hub = hub_cache() if hub is _REAL else hub
    folder = globals()["app_folder"]() if app_folder is _REAL else app_folder
    uv = uv_folders() if uv is _REAL else uv
    p = Plan()
    p.now = start_up_files() + (model_folders(hub) if models else [])
    p.later = list(uv) + [paths.app_dir()] + ([folder] if folder else [])
    rec = Path(recordings).resolve()

    def holds_recordings(x):
        x = Path(x).resolve()
        return x == rec or x in rec.parents or rec in x.parents

    p.kept = [x for x in p.now + p.later if holds_recordings(x)]
    p.now = [x for x in p.now if x not in p.kept]
    p.later = [x for x in p.later if x not in p.kept]
    return p


def folder_size(paths_) -> int:
    total = 0
    for p in paths_:
        for root, _, files in os.walk(p):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
    return total


def size_text(n: int) -> str:
    return "%.1f GB" % (n / 1e9) if n >= 1e9 else "%d MB" % round(n / 1e6)


def _qt_trash(p) -> bool:
    from PySide6.QtCore import QFile
    ok = QFile.moveToTrash(str(p))
    ok = ok[0] if isinstance(ok, tuple) else ok
    return bool(ok) and not Path(p).exists()


def trash(items, move=_qt_trash) -> list:
    """Moves each to the Trash. Returns those that could not be moved: they stay as they were."""
    failed = []
    for p in items:
        try:
            ok = move(p)
        except OSError:
            ok = False
        if not ok:
            failed.append(p)
    return failed


def _ps(text) -> str:
    return "'%s'" % str(text).replace("'", "''")


def after_exit_script(pid: int, items) -> str:
    """PowerShell: waits for the app (pid) to exit, then sends each to the Recycle Bin."""
    return "\n".join([
        "Wait-Process -Id %d -ErrorAction SilentlyContinue" % pid,
        "Start-Sleep -Seconds 2",
        "Add-Type -AssemblyName Microsoft.VisualBasic",
        "$fs = [Microsoft.VisualBasic.FileIO.FileSystem]",
        "$ui = [Microsoft.VisualBasic.FileIO.UIOption]::OnlyErrorDialogs",
        "$bin = [Microsoft.VisualBasic.FileIO.RecycleOption]::SendToRecycleBin",
        "foreach ($p in @(%s)) {" % ", ".join(_ps(p) for p in items),
        "  try {",
        "    if (Test-Path -LiteralPath $p -PathType Container) { $fs::DeleteDirectory($p, $ui, $bin) }",
        "    elseif (Test-Path -LiteralPath $p) { $fs::DeleteFile($p, $ui, $bin) }",
        "  } catch { }",
        "}",
    ])


def start_after_exit(items) -> None:
    """Windows: the hidden helper that recycles what the app used, once it has exited."""
    script = after_exit_script(os.getpid(), items)
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                      "-EncodedCommand", base64.b64encode(script.encode("utf-16-le")).decode()],
                     cwd=str(Path.home()), creationflags=flags, close_fds=True)
