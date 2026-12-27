"""Settings and profiles, saved as JSON in the user's application data folder."""
import json
import os
import sys
from pathlib import Path


def _base(var, fallback):
    return Path(os.environ.get(var) or Path.home() / fallback) / "VoiceMacro"


if sys.platform == "win32":
    CONFIG, LOCAL = _base("APPDATA", "AppData/Roaming"), _base("LOCALAPPDATA", "AppData/Local")
else:
    CONFIG = _base("XDG_CONFIG_HOME", ".config")
    LOCAL = _base("XDG_DATA_HOME", ".local/share")
MODEL_DIR = LOCAL / "model"


def new_word(text):
    return {"word": text, "active": True, "threshold": 0.6, "cooldown": 1.0, "steps": []}


def new_profile(language="English"):
    return {"language": language, "sentences": True, "words": []}


class Store:
    def __init__(self, path=None):
        self.path = Path(path or CONFIG / "settings.json")
        self.warning = None
        self.data = {"profile": "Default", "device": "", "test_mode": False, "on_top": False,
                     "profiles": {"Default": new_profile()}}
        try:
            loaded = json.loads(self.path.read_text("utf-8"))
            self.data.update(loaded)
            for name, p in self.data["profiles"].items():
                self.data["profiles"][name] = {**new_profile(), **p}
                self.data["profiles"][name]["words"] = [
                    {**new_word(""), **x} for x in p.get("words", [])]
            if not self.data["profiles"]:
                self.data["profiles"]["Default"] = new_profile()
        except FileNotFoundError:
            pass
        except (ValueError, AttributeError, TypeError, OSError):
            self.data["profiles"] = {"Default": new_profile()}
            try:
                backup = self.path.with_suffix(".broken.json")
                os.replace(self.path, backup)
                self.warning = f"Settings could not be read. The old file is kept as {backup}"
            except OSError:
                self.warning = "Settings could not be read."
        if self.data["profile"] not in self.data["profiles"]:
            self.data["profile"] = next(iter(self.data["profiles"]))

    @property
    def profile(self):
        return self.data["profiles"][self.data["profile"]]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), "utf-8")
        os.replace(tmp, self.path)
