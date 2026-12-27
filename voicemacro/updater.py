"""Automatic updates from the main branch of the GitHub repository.

version.json there lists the app's files with their SHA-256. A newer version is downloaded and
checked completely into the update folder first. The next start moves it into place before
anything else is loaded, so an interrupted download or move can't leave a mixed version.
"""
import hashlib
import json
import os
import re
import shutil
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath

VERSION = "1.1.4"
RUNTIME = 1  # the bundled Python and libraries; a new number needs a new full download
REPO = "D1abetus/VoiceMacro"
SOURCE = f"https://raw.githubusercontent.com/{REPO}/main/"
ROOT = Path(__file__).resolve().parent.parent
CERTIFICATES = Path(__file__).parent / "assets" / "cacert.pem"


def installed():
    """Only the packaged app updates itself, never a copy of the source code."""
    return (ROOT / "VoiceMacro.exe").is_file()


def ssl_context():
    """Windows adds root certificates only when needed, so the usual ones are included."""
    context = ssl.create_default_context()
    if CERTIFICATES.is_file():
        context.load_verify_locations(cafile=str(CERTIFICATES))
    return context


def _get(name):
    for wait in (5, 20, 0):
        try:
            with urllib.request.urlopen(SOURCE + name, timeout=20, context=ssl_context()) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or not wait:  # GitHub asks to slow down now and then
                raise
            time.sleep(wait)


def _number(version):
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("The update has a bad version number.")
    return tuple(map(int, version.split(".")))


def _allowed(name):
    path = PurePosixPath(name)
    return (re.fullmatch(r"[\w./-]+", name) and ".." not in path.parts and not path.is_absolute()
            and (path.parts[0] == "voicemacro" and len(path.parts) > 1
                 or name in ("LUEMINUT.txt", "LICENSES.txt")))


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def fetch(root=ROOT, get=_get, current=VERSION):
    """Download a newer version into the update folder. Returns its number or None."""
    info = json.loads(get("version.json"))
    version, files = info["version"], info["files"]
    if _number(version) <= _number(current):
        return None
    if info["runtime"] != RUNTIME:
        raise RuntimeError(f"Version {version} needs a new full download from github.com/{REPO}")
    if not files or not all(_allowed(n) for n in files):
        raise ValueError("The update has unexpected files.")
    ready, part = root / "update", root / "update.part"
    if ready.is_dir():
        if json.loads((ready / "version.json").read_text("utf-8"))["version"] == version:
            return version
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir()
    for name, digest in files.items():
        if _digest(root / name) == digest:
            continue
        data = get(name)
        if hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError(f"{name} did not download correctly.")
        target = part / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (part / "version.json").write_text(json.dumps(info), "utf-8")
    shutil.rmtree(ready, ignore_errors=True)
    os.replace(part, ready)
    return version


def apply(root=ROOT, current=VERSION):
    """Move a downloaded update into place. Safe to repeat if it was interrupted."""
    ready = root / "update"
    if not (ready / "version.json").is_file():
        return None
    version = json.loads((ready / "version.json").read_text("utf-8"))["version"]
    if _number(version) < _number(current):  # left over from before a manual update
        shutil.rmtree(ready)
        return None
    for path in sorted(ready.rglob("*")):
        name = path.relative_to(ready)
        if path.is_file() and str(name) != "version.json":
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, target)
    shutil.rmtree(ready)
    return version
