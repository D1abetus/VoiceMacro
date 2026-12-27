import os
import sys
import traceback


def fail():
    """There is no console, so a start-up problem is shown in a message box."""
    if sys.platform != "win32":
        raise
    text = traceback.format_exc()[-1500:]
    try:  # a newer version may already have the fix
        from voicemacro import updater
        if updater.installed() and updater.fetch():
            text = "A newer version was downloaded. Start Voice Macro again.\n\n" + text
    except Exception:
        pass
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, text, "Voice Macro could not start", 0x10)
    return 1


try:
    from voicemacro import updater
    updated = None
    if updater.installed():
        try:
            updated = updater.apply()
        except OSError:
            pass  # for example no right to write to the folder; the installed version still works
    if updated:  # start over with the new files
        os.environ["VOICEMACRO_UPDATED"] = updated
        for name in [n for n in sys.modules if n.startswith("voicemacro.")]:
            if name != "voicemacro.__main__":
                del sys.modules[name]
        del sys.modules["voicemacro"].updater

    import onnxruntime  # noqa: F401  must load before Qt, which brings older runtime libraries

    from voicemacro.ui import main
    code = main()
except Exception:
    code = fail()
sys.exit(code)
