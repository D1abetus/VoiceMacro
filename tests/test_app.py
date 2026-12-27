import json
import os
import pickle
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent.parent))
import numpy as np
import onnxruntime  # noqa: F401
import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from voicemacro import engine, macro, store, ui, winio

MODEL = os.environ.get("VM_MODEL")
CLIPS = os.environ.get("VM_CLIPS")
F = {"type": "key", "vk": 70, "label": "F", "mods": []}


class IO:
    def __init__(self): self.log = []
    def key_event(self, vk, down): self.log.append(("key", vk, down))
    def move(self, x, y): self.log.append(("move", x, y))
    def button_event(self, b, down): self.log.append((b, down))
    def scroll(self, n): self.log.append(("scroll", n))
    def bring_to_front(self, t, e):
        if t == "missing": raise OSError("Window not found: missing")
        self.log.append(("front", t, e))


def run(steps, stop_after=None):
    io, out = IO(), []
    r = macro.Runner(io)
    assert r.start(steps, out.append)
    if stop_after:
        time.sleep(stop_after); r.stop()
    r.join(5)
    return io.log, out


def test_every_step_in_order():
    log, out = run([
        {"type": "front", "title": "Game", "exe": "g.exe"}, {"type": "move", "x": 5, "y": -6},
        {"type": "click", "button": "middle"}, {**F, "mods": ["Ctrl"]}, {"type": "scroll", "amount": -3},
        {"type": "wait", "seconds": 0.05, "random": 0.05}, {**F, "type": "hold", "seconds": 0.1}])
    assert out == [None]
    assert log == [("front", "Game", "g.exe"), ("move", 5, -6), ("middle", True), ("middle", False),
                   ("key", 17, True), ("key", 70, True), ("key", 70, False), ("key", 17, False),
                   ("scroll", -3), ("key", 70, True), ("key", 70, False)]


def test_stop_releases_held_key():
    t = time.time()
    log, out = run([{**F, "type": "hold", "seconds": 30}, F], stop_after=0.1)
    assert time.time() - t < 2 and out == ["stopped"]
    assert log == [("key", 70, True), ("key", 70, False)]


def test_failure_stops_macro():
    log, out = run([{"type": "front", "title": "missing", "exe": ""}, F])
    assert log == [] and "step 1" in out[0]


def test_one_macro_at_a_time():
    r = macro.Runner(IO())
    assert r.start([{"type": "wait", "seconds": 5}], lambda e: None)
    assert not r.start([F], lambda e: None)
    r.stop(); r.join(2)
    assert r.start([F], lambda e: None)
    r.join(2)


def test_store_roundtrip_and_broken_file(tmp_path):
    p = tmp_path / "a" / "s.json"
    s = store.Store(p); s.profile["words"].append(store.new_word("hyökkää")); s.save()
    assert store.Store(p).profile["words"][0]["word"] == "hyökkää"
    p.write_text("{broken")
    s = store.Store(p)
    assert s.warning and s.profile["words"] == [] and (tmp_path / "a" / "s.broken.json").exists()


def test_decide():
    a, b = store.new_word("kala"), store.new_word("avaa kartta")
    names = lambda r: [e["word"] for e, _ in r]
    assert names(ui.decide("Kala.", {"kala": .9, "avaa kartta": .7}, [a, b], True)) == ["kala"]
    assert ui.decide("Pala.", {"kala": .5}, [a, b], True) == []
    assert names(ui.decide("nyt avaa kartta ja kala", {}, [a, b], True)) == ["avaa kartta", "kala"]
    assert ui.decide("nyt avaa kartta ja kala", {}, [a, b], False) == []
    assert ui.decide("iso kalastaja tuli", {}, [a, b], True) == []
    a["active"] = False
    assert ui.decide("Kala.", {"kala": .9}, [a, b], True) == []


@pytest.fixture
def win(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    from voicemacro import listener
    monkeypatch.setattr(listener, "input_devices", lambda: ["Mic A"])
    s = store.Store(tmp_path / "s.json")
    for n in ("kala", "auto", "talo"):
        s.profile["words"].append(store.new_word(n))
    w = ui.MainWindow(s, runner=macro.Runner(IO()), hotkey=False)
    w.app = app
    yield w
    w.listener = None
    w.close()


def pump(w, until, seconds=5):
    end = time.time() + seconds
    while time.time() < end and not until():
        w.app.processEvents(); time.sleep(0.01)
    assert until()


def test_hits_macro_cooldown_and_test_mode(win):
    win.listener = object()
    win.entries[0]["steps"] = [F]
    io = win.runner.io
    win.test.setChecked(True)
    win._on_heard("Kala.", {"kala": 1.0}, 0.1)
    assert io.log == [] and win.words.item(0, 3).text() == "1"
    win.test.setChecked(False)
    win._on_heard("Kala.", {"kala": 1.0}, 0.1); win.runner.join(2)
    assert len(io.log) == 2
    win._on_heard("Kala.", {"kala": 1.0}, 0.1); win.runner.join(2)
    assert len(io.log) == 2 and win.words.item(0, 3).text() == "3"  # cooldown
    assert "cooldown" in win.output.toPlainText()


def test_apply_to_checked(win, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    win.entries[0]["steps"] = [F]
    win._fill_words(0)
    assert not win.apply.isEnabled()
    win.words.item(2, 0).setCheckState(ui.Qt.Checked)
    assert win.apply.isEnabled()
    win.apply.click()
    assert win.entries[2]["steps"] == [F] and win.entries[1]["steps"] == []
    win.entries[2]["steps"].clear()
    assert win.entries[0]["steps"] == [F]  # copies, not shared
    win._check_all(0); assert win.checked == {"kala", "auto", "talo"}
    win._check_all(0); assert win.checked == set()


def test_steps_edit_and_order(win, monkeypatch):
    made = iter([F, {"type": "wait", "seconds": 1.0, "random": 0}, {"type": "scroll", "amount": 2}])
    monkeypatch.setattr(win, "_step_dialog", lambda s: next(made))
    for k in ("key", "wait", "scroll"): win._add_step(k)
    kinds = lambda: [s["type"] for s in win.entries[0]["steps"]]
    assert kinds() == ["key", "wait", "scroll"]
    win._move_step(-1); assert kinds() == ["key", "scroll", "wait"]
    win._delete_step(); assert kinds() == ["key", "wait"]


def test_profiles(win, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    monkeypatch.setattr(win, "_ask", lambda *a: "Game")
    assert win.language.currentText() == "English"
    win.store.profile["language"] = "Finnish"
    win._new_profile(); assert win.store.data["profile"] == "Game" and win.words.rowCount() == 0
    assert win.language.currentText() == win.store.profile["language"] == "English"
    monkeypatch.setattr(win, "_ask", lambda *a: "Work"); win._rename_profile()
    assert set(win.store.data["profiles"]) == {"Default", "Work"} and win.profile.text().strip() == "Work"
    win._delete_profile(); assert win.words.rowCount() == 3
    assert json.loads(win.store.path.read_text("utf-8"))["profile"] == "Default"


@pytest.mark.parametrize("kind,step", [
    ("move", {"x": 10, "y": -20}), ("click", {"button": "right"}), ("scroll", {"amount": -4}),
    ("key", {"vk": 70, "label": "F", "mods": ["Ctrl"]}), ("wait", {"seconds": 1.5, "random": 2.0}),
    ("hold", {"vk": 87, "label": "W", "mods": [], "seconds": 2.0}),
    ("front", {"title": "Game", "exe": "g.exe"})])
def test_dialogs_keep_values(win, kind, step):
    d = ui.StepDialog(win, {"type": kind, **step}); d._accept()
    assert d.result() == QDialog.Accepted and d.result_step == {"type": kind, **step}
    assert macro.describe(d.result_step)


def test_read_position(win, monkeypatch):
    monkeypatch.setattr(winio, "cursor", lambda: (321, 654))
    d = ui.StepDialog(win, {"type": "move"})
    d.grab.click(); t = time.time()
    pump(win, lambda: d.x.value() == 321)
    assert 2.5 < time.time() - t < 4 and d.read() == {"type": "move", "x": 321, "y": 654}


@pytest.mark.skipif(not (MODEL and CLIPS), reason="needs the speech model and clips")
def test_spoken_word_runs_macro(win, monkeypatch):
    """Sound in, macro out: a fake microphone plays 'kala' and then 'kissa'."""
    from voicemacro import listener
    clips = pickle.load(open(CLIPS, "rb"))
    pick = lambda w: next(c[3] for c in clips if c[2] == w)
    noise = lambda s: np.random.default_rng(0).normal(0, .0005, int(16000 * s)).astype(np.float32)
    sound = np.concatenate([noise(1), pick("kala"), noise(1), pick("kissa"), noise(1.5)])

    class Mic:
        active = True
        def __init__(self, q): self.q = q
        def __enter__(self):
            threading.Thread(target=lambda: [self.q.put(sound[i:i + 512]) for i in
                                             range(0, len(sound) - 511, 512)], daemon=True).start()
            return self
        def __exit__(self, *a): pass
    monkeypatch.setattr(listener.Listener, "_open", lambda self: Mic(self.audio))
    monkeypatch.setattr(store, "MODEL_DIR", Path(MODEL))
    win.store.profile["language"] = "Finnish"
    win.entries[0]["steps"] = [F]
    win.toggle()
    pump(win, lambda: "no match" in win.output.toPlainText(), 40)
    assert win.words.item(0, 3).text() == "1"
    assert win.runner.io.log == [("key", 70, True), ("key", 70, False)]
    win.toggle(); pump(win, lambda: win.listener is None)
    assert win.listen.text().startswith("▶")
    print(win.output.toPlainText())


def test_key_capture(win, monkeypatch):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    monkeypatch.setattr(winio, "WINDOWS", True)
    k = ui.KeyEdit({})
    def press(key, vk, mods=Qt.NoModifier):
        QApplication.sendEvent(k, QKeyEvent(QEvent.KeyPress, key, mods, 0, vk, 0))
    press(Qt.Key_Tab, 0x09); assert k.text() == "Tab"
    press(Qt.Key_Control, 0xA2, Qt.ControlModifier); assert k.text() == "Ctrl"
    press(Qt.Key_C, 0x43, Qt.ControlModifier); assert k.value == {"vk": 67, "label": "C", "mods": ["Ctrl"]}
    press(Qt.Key_Escape, 0x1B); assert k.text() == "Esc"


class Server:
    """Serves version.json and files from memory, like the repository does."""
    def __init__(self, version, files, runtime=1):
        import hashlib
        self.files = dict(files); self.asked = []
        self.info = {"version": version, "runtime": runtime,
                     "files": {n: hashlib.sha256(d).hexdigest() for n, d in files.items()}}
    def __call__(self, name):
        self.asked.append(name)
        return json.dumps(self.info).encode() if name == "version.json" else self.files[name]


def test_update_download_and_apply(tmp_path):
    from voicemacro import updater
    (tmp_path / "voicemacro").mkdir()
    (tmp_path / "voicemacro/a.py").write_bytes(b"old")
    (tmp_path / "voicemacro/same.py").write_bytes(b"same")
    s = Server("1.2.0", {"voicemacro/a.py": b"new", "voicemacro/same.py": b"same",
                         "voicemacro/assets/b.bin": b"b"})
    assert updater.fetch(tmp_path, s, "1.10.0") is None and updater.fetch(tmp_path, s, "1.2.0") is None
    assert updater.apply(tmp_path) is None
    assert updater.fetch(tmp_path, s, "1.1.9") == "1.2.0"
    assert "voicemacro/same.py" not in s.asked  # unchanged files are not downloaded
    assert (tmp_path / "voicemacro/a.py").read_bytes() == b"old"  # untouched until the restart
    assert updater.apply(tmp_path) == "1.2.0"
    assert (tmp_path / "voicemacro/a.py").read_bytes() == b"new"
    assert (tmp_path / "voicemacro/assets/b.bin").read_bytes() == b"b"
    assert not (tmp_path / "update").exists() and updater.apply(tmp_path) is None
    s = Server("1.3.0", {"voicemacro/a.py": b"newer"}); updater.fetch(tmp_path, s, "1.2.0")
    assert updater.apply(tmp_path, "1.4.0") is None  # never goes back to an older version
    assert (tmp_path / "voicemacro/a.py").read_bytes() == b"new" and not (tmp_path / "update").exists()


@pytest.mark.parametrize("name", ["../x.py", "voicemacro/../../x", "/etc/x", "C:/x", "python/python.exe",
                                  "voicemacro\\..\\x", "voicemacro"])
def test_update_refuses_other_paths(tmp_path, name):
    from voicemacro import updater
    with pytest.raises(ValueError):
        updater.fetch(tmp_path, Server("9.0.0", {name: b"x"}), "1.0.0")
    assert list(tmp_path.iterdir()) == []


def test_update_refuses_damaged_or_new_runtime(tmp_path):
    from voicemacro import updater
    s = Server("9.0.0", {"voicemacro/a.py": b"x"}); s.files["voicemacro/a.py"] = b"changed"
    with pytest.raises(RuntimeError): updater.fetch(tmp_path, s, "1.0.0")
    assert updater.apply(tmp_path) is None
    with pytest.raises(RuntimeError, match="full download"):
        updater.fetch(tmp_path, Server("9.0.0", {"voicemacro/a.py": b"x"}, runtime=2), "1.0.0")


def test_version_json_is_current():
    root = Path(__file__).parent.parent
    sys.path.insert(0, str(root))
    import release
    assert json.loads((root / "version.json").read_text("utf-8")) == release.manifest(), \
        "run python release.py"


def test_number_fields_have_working_arrows(win):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractSpinBox
    win.app.setStyle("Fusion"); win.app.setStyleSheet(ui._stylesheet())
    win.show()
    checked = 0
    boxes = [(win, win.cooldown)]
    for step in ({"type": "scroll"}, {"type": "wait"}, {"type": "hold", **{k: F[k] for k in ("vk", "label")}},
                 {"type": "move"}):
        d = ui.StepDialog(win, step); d.show()
        boxes += [(d, b) for b in d.findChildren(QAbstractSpinBox)]
    win.app.processEvents()
    for _, b in boxes:
        b.setValue(5); up, down = QPoint(b.width() - 10, 6), QPoint(b.width() - 10, b.height() - 6)
        QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, up); high = b.value()
        QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, down); back = b.value()
        QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, down)
        assert high > 5 and back == 5 and b.value() < 5
        if b.suffix() == " s":
            assert round(high - 5, 3) == 0.1 and round(5 - b.value(), 3) == 0.1
        checked += 1
    assert checked == 7
    win.app.setStyleSheet("")


def test_profile_menu(win):
    items = lambda: [(a.text(), a.isChecked(), a.isEnabled()) for a in win.profile.menu().actions()
                     if not a.isSeparator()]
    win._fill_profile_menu()
    assert items() == [("Default", True, True), ("New profile...", False, True), ("Duplicate...", False, True),
                       ("Rename...", False, True), ("Delete", False, False)]
    win.store.data["profiles"]["R&D"] = store.new_profile()
    win._fill_profile_menu()
    assert items()[1] == ("R&&D", False, True) and items()[-1] == ("Delete", False, True)
    win.profile.menu().actions()[1].trigger()
    assert win.store.data["profile"] == "R&D" and win.profile.text().strip() == "R&&D"
    assert win.words.rowCount() == 0
