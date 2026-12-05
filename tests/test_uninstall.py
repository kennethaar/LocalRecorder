"""Uninstall: moves what the app put on this PC to the Trash (Recycle Bin on Windows). Never a
recording, never a permanent delete."""
import os
import subprocess
import sys

import pytest

from localrecorder import paths, uninstall

MODELS = ["models--mobiuslabsgmbh--faster-whisper-large-v3-turbo", "models--Systran--faster-whisper-large-v3",
          "models--istupakov--parakeet-tdt-0.6b-v2-onnx", "models--Xenova--paraphrase-multilingual-MiniLM-L12-v2",
          "models--unsloth--Qwen3-4B-Instruct-2507-GGUF"]


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """A PC with the app on it: its folder, settings, models, start-up and shortcut files, and a
    model of another app."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    hub = tmp_path / "hub"
    for m in MODELS + ["models--someone--other-app-model"]:
        (hub / m).mkdir(parents=True)
        (hub / m / "weights").write_bytes(b"x" * 1000)
    app = tmp_path / "LocalRecorder-main"
    app.mkdir()
    (app / "localrecorder.cmd").write_text("@echo off")
    files = [tmp_path / "config" / "autostart" / "localrecorder.desktop",
             tmp_path / "data" / "applications" / "localrecorder-toggle.desktop",
             tmp_path / "data" / "applications" / "localrecorder-mark.desktop"]
    for f in files:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("[Desktop Entry]")
    rec = tmp_path / "Documents" / "Meeting Recordings"
    rec.mkdir(parents=True)
    (rec / "call.wav").write_bytes(b"RIFF")
    return dict(hub=hub, app=app, files=files, rec=rec, uv=[tmp_path / "uv-cache", tmp_path / "uv-python"])


def _plan(pc, models=True, **kw):
    args = dict(hub=pc["hub"], app_folder=pc["app"], uv=pc["uv"])
    args.update(kw)
    return uninstall.plan(models, pc["rec"], **args)


def test_uninstall_takes_the_app_its_settings_models_and_start_up_files(pc):
    p = _plan(pc)
    assert set(p.now) == set(pc["files"]) | {pc["hub"] / m for m in MODELS}
    assert p.later == pc["uv"] + [paths.app_dir(), pc["app"]]
    assert not p.kept


def test_another_apps_models_stay(pc):
    p = _plan(pc)
    assert pc["hub"] / "models--someone--other-app-model" not in p.now + p.later


def test_without_the_models_ticked_the_models_stay(pc):
    p = _plan(pc, models=False)
    assert not any(str(x).startswith(str(pc["hub"])) for x in p.now + p.later)


def test_a_folder_holding_the_recordings_is_kept(pc):
    p = uninstall.plan(True, pc["app"] / "Meeting Recordings", hub=pc["hub"], app_folder=pc["app"], uv=[])
    assert pc["app"] not in p.later and p.kept == [pc["app"]]


def test_a_developers_clone_is_not_the_app_folder(pc):
    (pc["app"] / ".git").mkdir()
    assert uninstall.app_folder(pc["app"]) is None
    (pc["app"] / ".git").rmdir()
    assert uninstall.app_folder(pc["app"]) == pc["app"]


def test_what_cannot_be_moved_to_the_trash_is_left_and_named(pc):
    moved = []

    def move(p):
        moved.append(p)
        return p != pc["files"][0]

    assert uninstall.trash(pc["files"], move) == [pc["files"][0]]
    assert moved == pc["files"]
    assert all(f.exists() for f in pc["files"])   # the fake moved nothing, and nothing was deleted


def test_on_windows_the_files_in_use_go_to_the_recycle_bin_after_the_app_exits(pc):
    script = uninstall.after_exit_script(1234, [pc["app"], pc["rec"].parent / "it's here"])
    assert "Wait-Process -Id 1234" in script
    assert "SendToRecycleBin" in script and "'%s'" % pc["app"] in script
    assert "it''s here" in script                     # quoted for PowerShell
    for deletes in ("Remove-Item", "rmdir", "rd ", "del ", "DeletePermanently"):
        assert deletes not in script


@pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("LOCALRECORDER_LIVE"),
                    reason="moves a test folder to the real Recycle Bin")
def test_the_after_exit_script_really_recycles(tmp_path):
    gone = tmp_path / "localrecorder-uninstall-test"
    gone.mkdir()
    (gone / "a.txt").write_text("x")
    script = uninstall.after_exit_script(0, [gone])
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=60, check=True)
    assert not gone.exists()


def test_the_models_folders_are_the_ones_the_app_downloads():
    from faster_whisper.utils import _MODELS
    from localrecorder import meaning, notes, transcribe
    want = {_MODELS[transcribe.FAST_MODEL], _MODELS[transcribe.FULL_MODEL], transcribe.PARAKEET_REPO,
            meaning.REPO, notes.MODEL_REPO}
    assert set(uninstall.MODEL_REPOS) == want


def test_sizes_read_plainly():
    assert uninstall.size_text(4_600_000_000) == "4.6 GB"
    assert uninstall.size_text(310_000_000) == "310 MB"


def test_the_dialog_moves_to_the_trash_and_keeps_the_recordings(monkeypatch):
    from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton
    from localrecorder.windows import UninstallDialog
    QApplication.instance() or QApplication([])
    d = UninstallDialog("Recycle Bin", "4.6 GB", r"C:\Users\me\Documents\Meeting Recordings")
    texts = [w.text() for w in d.findChildren(QLabel)]
    assert "Moves the app and its settings to the Recycle Bin." in texts
    assert r"Your recordings stay in C:\Users\me\Documents\Meeting Recordings." in texts
    box, = d.findChildren(QCheckBox)
    assert box.text() == "Also the models (4.6 GB)" and box.isChecked()
    assert [b.text() for b in d.findChildren(QPushButton)] == ["Cancel", "Uninstall"]
    d.reject()
    d = UninstallDialog("Trash", "", "/home/me/Documents/Meeting Recordings")
    assert not d.findChildren(QCheckBox)                    # no models on this PC: no choice
    assert "Moves the app and its settings to the Trash." in [w.text() for w in d.findChildren(QLabel)]
    d.reject()


def test_the_menu_offers_uninstall_only_when_not_recording(tmp_path):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QMenu
    from localrecorder.app import App
    QApplication.instance() or QApplication([])
    for state, offered in (("Idle", True), ("Recording", False)):
        fake = SimpleNamespace(menu=QMenu(), s=SimpleNamespace(folder=str(tmp_path)), state=state, tx_state="",
                               tx_step=0, tx_percent=0, toggle=lambda: None, open_search=lambda: None,
                               settings=lambda: None, help=lambda: None, quit=lambda: None,
                               uninstall=lambda: None, rename=lambda w: None, tell_others=lambda: None)
        App.build_menu(fake)
        assert ("Uninstall..." in [a.text() for a in fake.menu.actions()]) == offered
