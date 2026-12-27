"""Writes version.json for the version in voicemacro/updater.py. Run before every push to main:
installed apps update themselves from what version.json lists there."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent


def manifest():
    scope = {"__file__": str(HERE / "voicemacro" / "updater.py"), "__name__": "updater"}
    exec((HERE / "voicemacro" / "updater.py").read_text("utf-8"), scope)
    files = [p for p in (HERE / "voicemacro").rglob("*")
             if p.is_file() and "__pycache__" not in p.parts]
    files += [HERE / "LUEMINUT.txt", HERE / "LICENSES.txt"]
    return {"version": scope["VERSION"], "runtime": scope["RUNTIME"],
            "files": {p.relative_to(HERE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in sorted(files)}}


if __name__ == "__main__":
    (HERE / "version.json").write_text(json.dumps(manifest(), indent=2) + "\n", "utf-8")
