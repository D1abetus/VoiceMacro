"""Builds the portable Windows folder and zip on any system: python build_windows.py OUT_DIR"""
import io
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

PYTHON = "3.12.10"
PACKAGES = ["PySide6-Essentials==6.12.1", "shiboken6==6.12.1", "numpy==2.5.5",
            "onnxruntime==1.32.0", "sounddevice==0.5.6", "cffi==2.1.1", "pycparser==3.12",
            "flatbuffers==26.12.11", "protobuf==7.37.1", "packaging==26.4"]
# Qt parts the app uses; the rest of the PySide6 wheel is left out.
QT_KEEP = re.compile(r"PySide6/(__init__\.py|_config\.py|_git_pyside_version\.py|Qt(Core|Gui|Widgets)\.pyd"
                     r"|Qt6(Core|Gui|Widgets)\.dll|pyside6\.abi3\.dll|(msvcp|vcruntime|concrt)\S*\.dll"
                     r"|plugins/(platforms/qwindows|styles/\w+|imageformats/qico)\.dll)$")
HERE = Path(__file__).parent


def main(out):
    out = Path(out)
    app = out / "VoiceMacro"
    shutil.rmtree(app, ignore_errors=True)
    wheels = out / "wheels"
    wheels.mkdir(parents=True, exist_ok=True)
    url = f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg"
    pkg = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(url).read()))
    for n in pkg.namelist():
        if n.startswith("tools/") and not re.search(
                r"/(include|libs|Scripts|test|idlelib|ensurepip|site-packages|venv|lib2to3)/|\.pdb$", n):
            target = app / "python" / n[len("tools/"):]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(pkg.read(n))
    subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps",
                    "--only-binary=:all:", "--platform", "win_amd64", "--python-version", "3.12",
                    "--implementation", "cp", "--abi", "cp312", "--abi", "abi3", "--abi", "none",
                    "-d", str(wheels), *PACKAGES], check=True)
    site = app / "python" / "Lib" / "site-packages"
    for wheel in wheels.glob("*.whl"):
        with zipfile.ZipFile(wheel) as z:
            for n in z.namelist():
                if n.startswith("PySide6/") and not QT_KEEP.match(n):
                    continue
                if re.search(r"/(tests?|tools|transformers|quantization)/|\.(pyi|lib|a)$", n) \
                        and not n.startswith("numpy/"):
                    continue
                z.extract(n, site)
    # Next to python.exe, so that onnxruntime works without Microsoft's runtime being installed.
    for dll in (site / "PySide6").glob("msvcp140*.dll"):
        shutil.copy(dll, app / "python" / dll.name)
    shutil.copytree(HERE / "voicemacro", app / "voicemacro",
                    ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("LUEMINUT.txt", "LICENSES.txt"):
        shutil.copy(HERE / f, app / f)
    # The small launcher that pip also uses: it starts pythonw with the script appended to it.
    subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "-d", str(out),
                    "distlib==0.4.0"], check=True)
    with zipfile.ZipFile(next(out.glob("distlib-*.whl"))) as z:
        stub = z.read("distlib/w64.exe")
    script = io.BytesIO()
    with zipfile.ZipFile(script, "w") as z:
        z.writestr("__main__.py",
                   "import os, sys\n"
                   "root = os.path.dirname(os.path.abspath(sys.argv[0]))\n"
                   "sys.path.insert(0, root)\n"
                   "import runpy\nrunpy.run_module('voicemacro', run_name='__main__')\n")
    (app / "VoiceMacro.exe").write_bytes(
        stub + b"#!<launcher_dir>\\python\\pythonw.exe -I\r\n" + script.getvalue())
    shutil.make_archive(str(out / "VoiceMacro"), "zip", out, "VoiceMacro")


if __name__ == "__main__":
    main(sys.argv[1])
