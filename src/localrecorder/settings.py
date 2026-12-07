"""settings.ini: the same keys as the Windows Meeting Recorder, so the rules carry over.
Missing keys fall back to defaults."""
import configparser
from dataclasses import dataclass, fields
from pathlib import Path

from .paths import app_dir, default_folder

MODELS = ("large-v3-turbo", "large-v3")


@dataclass
class Settings:
    folder: str = ""
    shortcut: str = "Ctrl+Alt+R"
    latest: str = ""
    microphone: str = ""        # device id, "" = the system default
    microphone_name: str = ""   # shown while that microphone is not connected
    speakers: str = ""          # device id, "" = every speaker and headset
    speakers_name: str = ""
    only_me: bool = False
    model: str = "large-v3-turbo"   # kept for the Windows app's settings.ini; the language picks the model now
    detect: bool = True         # record when a call starts
    x: int = -1                 # the panel's place; -1 = not placed yet
    y: int = -1
    told_tray: bool = False   # the first close said the app is still in the tray
    notes_format: str = "Email"   # Copy notes: one of notes.FORMATS
    keep_models: bool = False   # Keep the AI loaded: speech and summary models stay between jobs

    @staticmethod
    def path() -> Path:
        return app_dir() / "settings.ini"

    @classmethod
    def exists(cls) -> bool:
        return cls.path().exists()

    @classmethod
    def load(cls) -> "Settings":
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        cp.read(cls.path(), encoding="utf-8")
        s = cls()
        sec = cp["Settings"] if cp.has_section("Settings") else {}
        ui = cp["UI"] if cp.has_section("UI") else {}
        s.folder = sec.get("Folder", "") or str(default_folder())
        s.shortcut = sec.get("Shortcut", s.shortcut)
        s.latest = sec.get("Latest", "")
        s.microphone = sec.get("Microphone", "")
        s.microphone_name = sec.get("MicrophoneName", "")
        s.speakers = sec.get("Speakers", "")
        s.speakers_name = sec.get("SpeakersName", "")
        s.only_me = sec.get("OnlyMe", "0") == "1"
        s.detect = sec.get("Detect", "1") == "1"
        s.keep_models = sec.get("KeepModels", "0") == "1"
        s.model = sec.get("Model", s.model) if sec.get("Model", s.model) in MODELS else MODELS[0]
        try:
            s.x, s.y = int(ui.get("X", -1)), int(ui.get("Y", -1))
        except ValueError:
            s.x = s.y = -1
        s.told_tray = ui.get("ToldTray", "0") == "1"
        s.notes_format = ui.get("NotesFormat", s.notes_format)
        return s

    def save(self) -> None:
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        cp["Settings"] = {
            "Folder": self.folder, "Shortcut": self.shortcut, "Latest": self.latest,
            "Microphone": self.microphone, "MicrophoneName": self.microphone_name,
            "Speakers": self.speakers, "SpeakersName": self.speakers_name,
            "OnlyMe": "1" if self.only_me else "0", "Model": self.model,
            "Detect": "1" if self.detect else "0", "KeepModels": "1" if self.keep_models else "0",
        }
        cp["UI"] = {"X": str(self.x), "Y": str(self.y), "ToldTray": "1" if self.told_tray else "0",
                    "NotesFormat": self.notes_format}
        tmp = self.path().with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            cp.write(f)
        tmp.replace(self.path())
