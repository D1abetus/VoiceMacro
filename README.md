# VoiceMacro

Windows app that listens for words you choose, in English or Finnish, and runs a macro when it
hears one. Speech recognition runs on your own computer.

- User guide in Finnish: [LUEMINUT.txt](LUEMINUT.txt)
- Build the Windows zip on any system with Python 3.12 or newer: `python build_windows.py dist`
- Tests: `pip install onnxruntime numpy PySide6-Essentials sounddevice pytest`, then
  `pytest tests/test_app.py`

## Releasing an update

Installed apps check `version.json` on the `main` branch when they start and update themselves.

1. Raise `VERSION` in `voicemacro/updater.py`. Raise `RUNTIME` too if the bundled Python or
   libraries in `build_windows.py` change; those versions need a new full download.
2. Run `python release.py` and the tests.
3. Push to `main`.
