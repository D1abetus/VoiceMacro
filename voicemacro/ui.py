"""Main window."""
import copy
import os
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QAbstractNativeEventFilter, QEvent, QObject, QPointF, QRectF, \
    QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
    QDialogButtonBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QSlider, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import engine, macro, store, updater, winio

GREEN, AMBER, RED, GREY, TEXT, BLUE = ("#6fd38a", "#e8b04a", "#ef7d7d", "#8b919c", "#e6e8ec",
                                       "#2d6cdf")

STYLE = """
* { font-family: "Segoe UI", "Noto Sans", "DejaVu Sans"; font-size: 13px; color: #e6e8ec; }
QWidget#root, QDialog, QMessageBox, QInputDialog { background: #14161b; }
QFrame#panel { background: #1f2229; }
QLabel { background: transparent; }
QLabel#head { font-size: 15px; font-weight: 600; }
QLabel#state { font-size: 17px; font-weight: 600; }
QLabel#dim { color: #8b919c; font-size: 12px; }
QPushButton { background: #2b2f38; border: none; padding: 7px 12px; }
QPushButton:hover { background: #363b46; }
QPushButton:pressed { background: #23262e; }
QPushButton:disabled { color: #5c616b; background: #23262d; }
QPushButton:focus { outline: none; border: 1px solid #4b7fdc; }
QPushButton#primary { background: #2d6cdf; }
QPushButton#primary:hover { background: #3c7af0; }
QPushButton#listen { background: #23824a; font-size: 15px; font-weight: 600; }
QPushButton#listen:hover { background: #2a9757; }
QPushButton#listen[on="true"] { background: #b23b3b; }
QPushButton#listen[on="true"]:hover { background: #c74848; }
QPushButton::menu-indicator { image: none; width: 0; }
QPushButton#profile { text-align: left; padding: 7px 9px; }
QPushButton#profile::menu-indicator { image: url(@TRIANGLE@); width: 12px; height: 7px;
    subcontrol-origin: padding; subcontrol-position: right center; right: 5px; }
QMenu#profile { background: #1f2229; border: 1px solid #c9ced8; padding: 2px 0; }
QMenu#profile::item { padding: 3px 14px 3px 13px; }
QMenu#profile::separator { height: 1px; background: #5c616b; margin: 4px 2px; }
QMenu#profile::indicator { width: 11px; height: 11px; left: 7px; }
QMenu#profile::indicator:checked { image: url(@CHECK@); }
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox { background: #2b2f38; border: 1px solid #2b2f38;
    padding: 5px 7px; selection-background-color: #2d6cdf; }
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: #4b7fdc; }
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled { color: #5c616b; }
QSpinBox, QDoubleSpinBox { padding-right: 24px; min-height: 20px; }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border;
    subcontrol-position: top right; width: 22px; border: none; background: #363b46; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border;
    subcontrol-position: bottom right; width: 22px; border: none; background: #363b46; }
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::down-button:hover { background: #4b7fdc; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url(@UP@); width: 10px; height: 6px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url(@ARROW@); width: 10px;
    height: 6px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: url(@ARROW@); width: 10px; height: 6px; }
QComboBox QAbstractItemView, QMenu { background: #2b2f38; border: 1px solid #3a3f4b;
    selection-background-color: #26446e; outline: 0; }
QMenu::item { padding: 6px 22px; } QMenu::item:selected { background: #26446e; }
QMenu::item:disabled { color: #5c616b; }
QTableWidget, QPlainTextEdit, QListWidget { background: #111316; border: 1px solid #333843;
    outline: 0; }
QTableWidget::item { padding: 0 6px; border: none; }
QTableWidget::item:selected, QListWidget::item:selected { background: #26446e; color: #ffffff; }
QListWidget::item { padding: 5px; }
QHeaderView { background: #1a1d23; }
QHeaderView::section { background: #1a1d23; color: #a5abb6; border: none; padding: 4px 6px; }
QCheckBox { spacing: 6px; }
QCheckBox::indicator, QTableWidget::indicator { width: 11px; height: 11px;
    border: 1px solid #aab0bb; background: #14161b; }
QCheckBox::indicator:checked, QTableWidget::indicator:checked { background: #2d6cdf;
    image: url(@CHECK@); }
QSlider::groove:horizontal { height: 14px; background: #2b2f38; }
QSlider::handle:horizontal { width: 28px; background: #2d6cdf; }
QSlider::handle:horizontal:disabled { background: #444a56; }
QScrollBar:vertical { background: #14161b; width: 10px; }
QScrollBar::handle:vertical { background: #3a3f4b; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QToolTip { background: #2b2f38; color: #e6e8ec; border: 1px solid #3a3f4b; }
"""


def _stylesheet():
    """Qt style sheets need images as files, so the small marks are drawn once."""
    folder = store.LOCAL / "ui"
    folder.mkdir(parents=True, exist_ok=True)

    def draw(name, size, points, filled=False):
        pix = QPixmap(size)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("white"), 1.8))
        shape = QPolygonF([QPointF(*q) for q in points])
        if filled:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("white"))
            p.drawPolygon(shape)
        else:
            p.drawPolyline(shape)
        p.end()
        path = folder / name
        pix.save(str(path))
        return path.as_posix()

    return (STYLE.replace("@TRIANGLE@", draw("triangle.png", QSize(12, 7),
                                            [(0, 0), (12, 0), (6, 7)], True))
            .replace("@UP@", draw("up.png", QSize(10, 6), [(1, 5), (5, 1), (9, 5)]))
            .replace("@ARROW@", draw("arrow.png", QSize(10, 6), [(1, 1), (5, 5), (9, 1)]))
            .replace("@CHECK@", draw("check.png", QSize(11, 11), [(2, 6), (4.5, 8.5), (9, 3)])))


def app_icon():
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#23824a"))
    p.drawRoundedRect(0, 0, 64, 64, 12, 12)
    p.setBrush(QColor("white"))
    for i, h in enumerate((16, 34, 46, 28, 14)):
        p.drawRoundedRect(QRectF(9 + i * 10, 32 - h / 2, 6, h), 3, 3)
    p.end()
    return QIcon(pix)


def decide(text, scores, words, sentences):
    """Which words were said: [(word entry, score)]. At most one match by sound; otherwise,
    if allowed, every listed word that the transcript contains."""
    active = [w for w in words if w["active"]]
    over = [w for w in active if scores.get(w["word"], 0) >= w["threshold"]]
    if over:
        best = max(over, key=lambda w: scores[w["word"]])
        return [(best, scores[best["word"]])]
    if sentences and len(engine.normalize(text).split()) > 1:
        by_name = {w["word"]: w for w in active}
        return [(by_name[n], None) for n in engine.words_in_sentence(text, by_name)]
    return []


def label(text, name=None, wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text, slot, name=None, tip=None):
    b = QPushButton(text)
    b.clicked.connect(lambda: slot())
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
    return b


def spin(value, low, high, step=0.1, decimals=1, suffix=" s"):
    s = QDoubleSpinBox()
    s.setRange(low, high)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    s.setAccelerated(True)  # speeds up while an arrow is held down
    s.setSuffix(suffix)
    s.setValue(value)
    return s


class Bridge(QObject):
    """Carries events from the listener and macro threads to the interface."""
    state = Signal(str, float)
    ready = Signal()
    level = Signal(float)
    heard = Signal(str, object, float)
    error = Signal(str)
    end = Signal()
    macro_done = Signal(str, object)
    update_ready = Signal(str)
    update_failed = Signal(str)

    def on_state(self, text, fraction): self.state.emit(text, fraction)
    def on_ready(self): self.ready.emit()
    def on_level(self, v): self.level.emit(v)
    def on_heard(self, text, scores, seconds): self.heard.emit(text, scores, seconds)
    def on_error(self, text): self.error.emit(text)
    def on_end(self): self.end.emit()


class HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, pressed):
        super().__init__()
        self.pressed = pressed

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG" and winio.is_hotkey(message):
            QTimer.singleShot(0, self.pressed)
        return False, 0


class KeyEdit(QLineEdit):
    """Shows the next key pressed while it has focus, together with Ctrl, Shift and Alt."""

    def __init__(self, step):
        super().__init__()
        self.setReadOnly(True)
        self.setPlaceholderText("Click here and press a key")
        self.value = None
        if "vk" in step:
            self.set(step["vk"], step["label"], step.get("mods", []))

    def set(self, vk, name, mods):
        self.value = {"vk": vk, "label": name, "mods": mods}
        self.setText("+".join(mods + [name]))

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride:
            e.accept()
            return True
        if e.type() == QEvent.KeyPress:
            self._pressed(e)
            return True
        return super().event(e)

    def _pressed(self, e):
        vk = e.nativeVirtualKey() if winio.WINDOWS else e.key() if 0x30 <= e.key() <= 0x5A else 0
        if not vk or e.isAutoRepeat():
            return
        vk = {0xA0: 0x10, 0xA1: 0x10, 0xA2: 0x11, 0xA3: 0x11, 0xA4: 0x12, 0xA5: 0x12}.get(vk, vk)
        held = [n for n, flag in (("Ctrl", Qt.ControlModifier), ("Shift", Qt.ShiftModifier),
                                  ("Alt", Qt.AltModifier)) if e.modifiers() & flag]
        self.set(vk, winio.key_label(vk), [m for m in held if winio.MODIFIERS[m] != vk])


class StepDialog(QDialog):
    def __init__(self, parent, step):
        super().__init__(parent)
        self.kind = step["type"]
        self.setWindowTitle(macro.TITLES[self.kind])
        self.setMinimumWidth(380)
        self.form = QFormLayout()
        self.form.setVerticalSpacing(10)
        getattr(self, "_" + self.kind)(step)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = box.button(QDialogButtonBox.Ok)
        self.ok.setObjectName("primary")
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        self.problem = label("", "dim", True)
        lay = QVBoxLayout(self)
        lay.addLayout(self.form)
        lay.addWidget(self.problem)
        lay.addWidget(box)

    def _accept(self):
        self.result_step = self.read()
        if self.result_step:
            self.accept()

    def _fail(self, text):
        self.problem.setText(text)

    # Each method below builds the fields of one step type and sets self.read.
    def _move(self, s):
        self.x, self.y = QSpinBox(), QSpinBox()
        for f, k in ((self.x, "x"), (self.y, "y")):
            f.setRange(-32768, 32767)
            f.setValue(s.get(k, 0))
        self.form.addRow("X", self.x)
        self.form.addRow("Y", self.y)
        self.grab = button("Read position in 3 s", self._start_grab)
        self.form.addRow(self.grab)
        self.form.addRow(label("Press the button and move the mouse to the target. "
                               "The position is read when the countdown ends.", "dim", True))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.read = lambda: {"type": "move", "x": self.x.value(), "y": self.y.value()}

    def _start_grab(self):
        self.left = 3
        self.grab.setEnabled(False)
        self.grab.setText("Reading in 3…")
        self.timer.start(1000)

    def _tick(self):
        self.left -= 1
        if self.left:
            self.grab.setText(f"Reading in {self.left}…")
            return
        self.timer.stop()
        x, y = winio.cursor()
        self.x.setValue(x)
        self.y.setValue(y)
        self.grab.setEnabled(True)
        self.grab.setText("Read position in 3 s")

    def _click(self, s):
        c = QComboBox()
        c.addItems(["Left", "Right", "Middle"])
        c.setCurrentText(s.get("button", "left").capitalize())
        self.form.addRow("Button", c)
        self.read = lambda: {"type": "click", "button": c.currentText().lower()}

    def _key(self, s):
        self.key = KeyEdit(s)
        self.form.addRow("Key", self.key)

        def read():
            if not self.key.value:
                return self._fail("Click the field and press a key first.")
            return {"type": "key", **self.key.value}
        self.read = read

    def _hold(self, s):
        self._key(s)
        sec = spin(s.get("seconds", 1.0), 0.1, 600)
        self.form.addRow("Hold for", sec)
        base = self.read

        def read():
            step = base()
            return step and {**step, "type": "hold", "seconds": round(sec.value(), 1)}
        self.read = read

    def _scroll(self, s):
        a = QSpinBox()
        a.setRange(-100, 100)
        a.setValue(s.get("amount", 3))
        self.form.addRow("Notches", a)
        self.form.addRow(label("Plus scrolls up, minus scrolls down.", "dim"))
        self.read = lambda: ({"type": "scroll", "amount": a.value()} if a.value()
                             else self._fail("Enter a number other than 0."))

    def _front(self, s):
        self.found = QListWidget()
        title, exe = QLineEdit(s.get("title", "")), QLineEdit(s.get("exe", ""))

        def fill():
            self.found.clear()
            self.items = [(t, x) for _, t, x in winio.windows()]
            self.found.addItems([f"{t}  ({x})" if x else t for t, x in self.items])

        def pick(row):
            if row >= 0:
                title.setText(self.items[row][0])
                exe.setText(self.items[row][1])
        fill()
        self.found.currentRowChanged.connect(pick)
        self.form.addRow(label("Open windows"))
        self.form.addRow(self.found)
        self.form.addRow(button("Refresh", fill))
        self.form.addRow("Title", title)
        self.form.addRow("Program", exe)
        self.read = lambda: ({"type": "front", "title": title.text().strip(),
                              "exe": exe.text().strip()}
                             if title.text().strip() or exe.text().strip()
                             else self._fail("Choose a window from the list."))

    def _wait(self, s):
        sec, rnd = spin(s.get("seconds", 1.0), 0, 3600), spin(s.get("random", 0.0), 0, 3600)
        self.form.addRow("Wait", sec)
        self.form.addRow("Plus random, up to", rnd)
        self.read = lambda: {"type": "wait", "seconds": round(sec.value(), 1),
                             "random": round(rnd.value(), 1)}


class LevelBar(QWidget):
    """Thin input level bar: shows that the microphone is heard."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(120, 6)
        self.setToolTip("Input level")
        self.level = 0.0

    def set(self, level):
        self.level = level
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#2b2f38"))
        p.fillRect(QRectF(0, 0, min(1.0, self.level ** 0.5) * self.width(), self.height()),
                   QColor("#23824a"))


class Table(QTableWidget):
    def __init__(self, headers, stretch, widths):
        super().__init__(0, len(headers))
        self.setHorizontalHeaderLabels(headers)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(26)
        self.setShowGrid(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        head = self.horizontalHeader()
        head.setHighlightSections(False)
        head.setMinimumSectionSize(24)
        for i, width in enumerate(widths):
            head.setSectionResizeMode(i, QHeaderView.Stretch if i == stretch else QHeaderView.Fixed)
            if width:
                self.setColumnWidth(i, width)


def cell(text, align=Qt.AlignCenter):
    item = QTableWidgetItem(text)
    item.setTextAlignment(align | Qt.AlignVCenter)
    return item


class MainWindow(QWidget):
    def __init__(self, settings=None, listener_class=None, runner=None, hotkey=True):
        super().__init__()
        from . import listener
        self.audio = listener
        self.listener_class = listener_class or listener.Listener
        self.store = settings or store.Store()
        self.runner = runner or macro.Runner()
        self.listener, self.again = None, False
        self.hits, self.last_hit, self.checked = {}, {}, set()
        self.filling = False
        self.bridge = b = Bridge()
        b.state.connect(self._on_state)
        b.ready.connect(self._on_ready)
        b.level.connect(self._on_level)
        b.heard.connect(self._on_heard)
        b.error.connect(self._on_error)
        b.end.connect(self._on_end)
        b.macro_done.connect(self._on_macro_done)
        b.update_ready.connect(self._on_update_ready)
        b.update_failed.connect(lambda e: self.log(f"Could not check for updates: {e}", GREY))
        self.setObjectName("root")
        self.setWindowTitle(f"Voice Macro {updater.VERSION}")
        self.setWindowIcon(app_icon())
        self._build()
        self.resize(1166, 732)
        self._load_devices()
        self._load_profiles()
        self.on_top.setChecked(self.store.data["on_top"])
        self._status("Ready", "F7 starts and stops, also from inside a game")
        if self.store.warning:
            self.log(self.store.warning, RED)
        if os.environ.pop("VOICEMACRO_UPDATED", None):
            self.log(f"Updated to version {updater.VERSION}.", GREEN)
        if updater.installed():
            self._check_updates()
            self.update_timer = QTimer(self)
            self.update_timer.timeout.connect(self._check_updates)
            self.update_timer.start(6 * 3600 * 1000)
        if hotkey:
            self.hotkey = HotkeyFilter(self.toggle)
            QApplication.instance().installNativeEventFilter(self.hotkey)
            if not winio.register_hotkey(winio.VK["F7"]):
                self.log("F7 is already used by another program. Use the Listen button instead.",
                         RED)

    # ---- layout -----------------------------------------------------------------------
    def _panel(self, title):
        frame = QFrame()
        frame.setObjectName("panel")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        lay.addWidget(label(title, "head"))
        return frame, lay

    def _build(self):
        d = self.store.data
        self.listen = button("▶ Listen (F7)", self.toggle, "listen")
        self.listen.setFixedSize(204, 50)
        self.listen.setFocusPolicy(Qt.NoFocus)  # so that a macro's Space can't press it
        self.state, self.detail = label("", "state"), label("", "dim")
        self.profile = QPushButton()
        self.profile.setObjectName("profile")
        self.profile.setFixedWidth(175)
        menu = QMenu(self.profile)
        menu.setObjectName("profile")
        menu.setMinimumWidth(175)
        menu.aboutToShow.connect(self._fill_profile_menu)
        self.profile.setMenu(menu)
        self.test = QCheckBox("Test mode: detect, but don't run macros")
        self.test.setChecked(d["test_mode"])
        self.test.toggled.connect(lambda v: self._set("test_mode", v))
        self.on_top = QCheckBox("Keep this window on top")
        self.on_top.toggled.connect(self._set_on_top)

        self.restart = button("Restart to update", self._restart, "primary")
        self.restart.hide()
        text = QVBoxLayout()
        text.addWidget(self.state)
        text.addWidget(self.detail)
        prof = QGridLayout()
        prof.setSpacing(4)
        prof.addWidget(label("Profile", "dim"), 0, 0)
        prof.addWidget(self.profile, 1, 0)
        checks = QVBoxLayout()
        checks.addWidget(self.test)
        checks.addWidget(self.on_top)
        top = QHBoxLayout()
        top.setSpacing(14)
        top.addWidget(self.listen)
        top.addLayout(text, 1)
        top.addWidget(self.restart)
        top.addLayout(prof)
        top.addLayout(checks)

        left, right = QVBoxLayout(), QVBoxLayout()
        for col in (left, right):
            col.setSpacing(12)
        left.addWidget(self._source_panel())
        left.addWidget(self._words_panel(), 1)
        right.addWidget(self._macro_panel(), 6)
        right.addWidget(self._monitor_panel(), 5)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addLayout(left, 45)
        body.addLayout(right, 55)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 9, 8, 6)
        lay.setSpacing(11)
        lay.addLayout(top)
        lay.addLayout(body, 1)

    def _source_panel(self):
        frame, lay = self._panel("Speech input")
        self.device = QComboBox()
        self.device.activated.connect(self._set_device)
        self.language = QComboBox()
        self.language.addItems(list(engine.LANGUAGES))
        self.language.activated.connect(self._set_language)
        self.sentences = QCheckBox("Also react when a word is part of a longer sentence")
        self.sentences.toggled.connect(self._set_sentences)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        grid.setSpacing(8)
        grid.addWidget(label("Input device"), 0, 0)
        grid.addWidget(self.device, 0, 1)
        grid.addWidget(button("Refresh", self._refresh_devices), 0, 2)
        grid.addWidget(label("Language"), 1, 0)
        grid.addWidget(self.language, 1, 1)
        lay.addLayout(grid)
        lay.addWidget(self.sentences)
        return frame

    def _words_panel(self):
        frame, lay = self._panel("Words")
        self.words = Table(["", "Word", "Active", "Hits"], 1, [34, 0, 70, 64])
        self.words.horizontalHeaderItem(0).setText("☐")
        self.words.horizontalHeaderItem(1).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.words.horizontalHeader().setSectionsClickable(True)
        self.words.horizontalHeader().sectionClicked.connect(self._check_all)
        self.words.itemSelectionChanged.connect(self._select_word)
        self.words.itemChanged.connect(self._item_changed)
        self.words.cellDoubleClicked.connect(
            lambda _, col: self._toggle_active() if col == 2 else col == 1 and self._edit_word())
        lay.addWidget(self.words, 1)
        self.b_active = button("Activate", self._toggle_active)
        self.b_edit = button("Edit", self._edit_word)
        self.b_del = button("Delete", self._delete_word)
        self.b_reset = button("Reset hits", self._reset_hits)
        rows = QGridLayout()
        rows.setSpacing(6)
        rows.addWidget(button("+ Add word", self._add_word, "primary"), 0, 0)
        rows.addWidget(self.b_edit, 0, 1)
        rows.addWidget(self.b_active, 0, 2)
        rows.addWidget(self.b_del, 1, 0)
        rows.addWidget(self.b_reset, 1, 1, 1, 2)
        for i in range(3):
            rows.setColumnStretch(i, 1)
        lay.addLayout(rows)
        lay.addWidget(label("Separate other accepted spellings with a comma, for example: "
                            "kala, kalaa", "dim", True))
        return frame

    def _macro_panel(self):
        frame, lay = self._panel("Macro for the selected word")
        self.macro_title = frame.findChild(QLabel, "head")
        self.threshold = QSlider(Qt.Horizontal)
        self.threshold.setRange(5, 100)
        self.threshold.valueChanged.connect(self._set_threshold)
        self.threshold.setToolTip("Higher needs a more exact match. Lower reacts more easily.")
        self.threshold_text = label("")
        self.cooldown = spin(1, 0, 3600)
        self.cooldown.setFixedWidth(90)
        self.cooldown.valueChanged.connect(self._set_cooldown)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(label("Accuracy"))
        row.addWidget(self.threshold, 1)
        row.addWidget(self.threshold_text)
        row.addWidget(label("Cooldown"))
        row.addWidget(self.cooldown)
        lay.addLayout(row)
        self.steps = Table(["#", "When the word is heard, do this in order"], 1, [38, 0])
        self.steps.horizontalHeaderItem(1).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.steps.itemSelectionChanged.connect(self._update_buttons)
        self.steps.cellDoubleClicked.connect(lambda *_: self._edit_step())
        lay.addWidget(self.steps, 1)
        self.s_add = QPushButton("+ Add")
        menu = QMenu(self.s_add)
        for kind, title in macro.TYPES:
            menu.addAction(title, lambda k=kind: self._add_step(k))
        self.s_add.setMenu(menu)
        self.s_edit = button("Edit", self._edit_step)
        self.s_del = button("Delete", self._delete_step)
        self.s_up = button("▲", lambda: self._move_step(-1), tip="Move up")
        self.s_down = button("▼", lambda: self._move_step(1), tip="Move down")
        self.s_try = button("▶ Try it", self._try,
                            tip="Runs the macro after 2 seconds, so that you can switch windows")
        row = QHBoxLayout()
        row.setSpacing(6)
        for b, stretch in ((self.s_add, 3), (self.s_edit, 2), (self.s_del, 2), (self.s_up, 1),
                           (self.s_down, 1), (self.s_try, 3)):
            row.addWidget(b, stretch)
        lay.addLayout(row)
        self.apply = button("Apply this macro to checked words", self._apply_to_checked)
        lay.addWidget(self.apply)
        return frame

    def _monitor_panel(self):
        frame, lay = self._panel("Monitor")
        self.level = LevelBar()
        head = QHBoxLayout()
        head.addWidget(lay.takeAt(0).widget())
        head.addStretch(1)
        head.addWidget(self.level)
        lay.addLayout(head)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(500)
        lay.addWidget(self.output, 1)
        return frame

    # ---- helpers ----------------------------------------------------------------------
    def log(self, text, color=TEXT):
        safe = text.replace("&", "&amp;").replace("<", "&lt;")
        self.output.appendHtml(f'<span style="color:{GREY}">{time.strftime("%H:%M:%S")}</span> '
                               f'<span style="color:{color}">&nbsp;{safe}</span>')

    def _status(self, title, detail):
        self.state.setText(title)
        self.detail.setText(detail)

    def _save(self):
        try:
            self.store.save()
        except OSError as e:
            self.log(f"Settings could not be saved: {e}", RED)

    def _set(self, key, value):
        self.store.data[key] = value
        self._save()

    @property
    def entries(self):
        return self.store.profile["words"]

    @property
    def current(self):
        row = self.words.currentRow()
        return self.entries[row] if 0 <= row < len(self.entries) else None

    def _ask(self, title, prompt, text=""):
        value, ok = QInputDialog.getText(self, title, prompt, text=text)
        return " ".join(value.split()) if ok else ""

    def _confirm(self, text):
        return QMessageBox.question(self, "Voice Macro", text) == QMessageBox.Yes

    # ---- updates ------------------------------------------------------------------------
    def _check_updates(self):
        def work():
            try:
                version = updater.fetch()
                if version:
                    self.bridge.update_ready.emit(version)
            except Exception as e:
                self.bridge.update_failed.emit(str(e))
        threading.Thread(target=work, daemon=True).start()

    def _on_update_ready(self, version):
        if self.restart.isHidden():
            self.restart.show()
            self.log(f"Version {version} is downloaded. It is used the next time the app starts.",
                     GREEN)

    def _restart(self):
        self.close()
        subprocess.Popen([str(updater.ROOT / "VoiceMacro.exe")], cwd=str(updater.ROOT))

    # ---- profiles and input -------------------------------------------------------------
    def _show_profile_name(self):
        name = self.store.data["profile"]
        fits = self.profile.fontMetrics().elidedText(name, Qt.ElideRight, 135)
        # Qt ignores the left padding of a button that has a menu, hence the spaces.
        self.profile.setText("  " + fits.replace("&", "&&"))
        self.profile.setToolTip(name if fits != name else "")

    def _fill_profile_menu(self):
        menu, names = self.profile.menu(), list(self.store.data["profiles"])
        menu.clear()
        for name in names:
            action = menu.addAction(name.replace("&", "&&"),
                                    lambda n=name: self._switch_profile(n))
            action.setCheckable(True)
            action.setChecked(name == self.store.data["profile"])
        menu.addSeparator()
        menu.addAction("New profile...", self._new_profile)
        menu.addAction("Duplicate...", lambda: self._new_profile(copy_current=True))
        menu.addAction("Rename...", self._rename_profile)
        menu.addAction("Delete", self._delete_profile).setEnabled(len(names) > 1)

    def _load_profiles(self):
        self._show_profile_name()
        p = self.store.profile
        self.language.setCurrentText(p["language"])
        self.sentences.blockSignals(True)
        self.sentences.setChecked(p["sentences"])
        self.sentences.blockSignals(False)
        self.hits, self.last_hit, self.checked = {}, {}, set()
        self._fill_words(0)

    def _switch_profile(self, name):
        if name == self.store.data["profile"]:
            return
        self.runner.stop()
        self._set("profile", name)
        self._load_profiles()
        self.log(f"Profile: {name}")

    def _profile_name(self, title, text=""):
        name = self._ask(title, "Profile name", text)
        if name and name != text and name in self.store.data["profiles"]:
            QMessageBox.warning(self, "Voice Macro", f"There is already a profile called {name}.")
            return ""
        return name

    def _new_profile(self, copy_current=False):
        name = self._profile_name("Duplicate profile" if copy_current else "New profile")
        if name:
            self.store.data["profiles"][name] = (
                copy.deepcopy(self.store.profile) if copy_current
                else store.new_profile(self.store.profile["language"]))
            self._switch_profile(name)

    def _rename_profile(self):
        old = self.store.data["profile"]
        name = self._profile_name("Rename profile", old)
        if name and name != old:
            self.store.data["profiles"] = {name if k == old else k: v for k, v
                                           in self.store.data["profiles"].items()}
            self._set("profile", name)
            self._show_profile_name()

    def _delete_profile(self):
        name = self.store.data["profile"]
        if len(self.store.data["profiles"]) == 1:
            QMessageBox.information(self, "Voice Macro", "The last profile can't be deleted.")
        elif self._confirm(f"Delete the profile {name} with its words and macros?"):
            del self.store.data["profiles"][name]
            self._switch_profile(next(iter(self.store.data["profiles"])))

    def _load_devices(self):
        self.device.clear()
        self.device.addItem("Default input device", "")
        try:
            for name in self.audio.input_devices():
                self.device.addItem(name, name)
        except Exception as e:
            self.log(f"Input devices could not be read: {e}", RED)
        saved = self.store.data["device"]
        if saved and self.device.findData(saved) < 0:
            self.device.addItem(f"{saved} (not connected)", saved)
        self.device.setCurrentIndex(max(0, self.device.findData(saved)))

    def _refresh_devices(self):
        if self.listener:
            self.log("Stop listening before refreshing the devices.", AMBER)
            return
        try:
            self.audio.refresh_devices()
        except Exception as e:
            self.log(f"Input devices could not be read: {e}", RED)
        self._load_devices()

    def _set_device(self):
        self._set("device", self.device.currentData())
        if self.listener:
            self.again = True  # start again with the new device
            self.listener.stop()

    def _set_language(self):
        self.store.profile["language"] = self.language.currentText()
        self._save()
        self.log(f"Language: {self.language.currentText()}")

    def _set_sentences(self, on):
        self.store.profile["sentences"] = on
        self._save()

    def _set_on_top(self, on):
        self._set("on_top", on)
        if bool(self.windowFlags() & Qt.WindowStaysOnTopHint) != on:
            shown = self.isVisible()
            self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
            if shown:
                self.show()

    # ---- words --------------------------------------------------------------------------
    def _fill_words(self, select=None):
        self.filling = True
        self.words.setRowCount(len(self.entries))
        for r, e in enumerate(self.entries):
            box = QTableWidgetItem()
            box.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            box.setCheckState(Qt.Checked if e["word"] in self.checked else Qt.Unchecked)
            self.words.setItem(r, 0, box)
            self.words.setItem(r, 1, cell(e["word"], Qt.AlignLeft))
            self.words.setItem(r, 2, cell("Yes" if e["active"] else "No"))
            self.words.setItem(r, 3, cell(str(self.hits.get(e["word"], 0))))
            if not e["active"]:
                for c in (1, 2, 3):
                    self.words.item(r, c).setForeground(QColor(GREY))
        self.filling = False
        if select is not None and self.entries:
            self.words.selectRow(min(select, len(self.entries) - 1))
        self._select_word()

    def _item_changed(self, item):
        if self.filling or item.column() != 0:
            return
        word = self.entries[item.row()]["word"]
        (self.checked.add if item.checkState() == Qt.Checked else self.checked.discard)(word)
        self._update_buttons()

    def _check_all(self, column):
        if column == 0:
            names = {e["word"] for e in self.entries}
            self.checked = set() if self.checked == names else names
            self._fill_words(self.words.currentRow())

    def _select_word(self):
        e = self.current
        if e:
            self.threshold.blockSignals(True)
            self.threshold.setValue(round(e["threshold"] * 100))
            self.threshold.blockSignals(False)
            self.cooldown.blockSignals(True)
            self.cooldown.setValue(e["cooldown"])
            self.cooldown.blockSignals(False)
        self.macro_title.setText(f"Macro for “{e['word']}”" if e else "Macro for the selected word")
        self.threshold_text.setText(f"{e['threshold']:.2f}" if e else "")
        self._fill_steps(0)

    def _word_problem(self, text, editing=None):
        parts = engine.spellings(text)
        if not parts:
            return "Write at least one word."
        taken = {s for e in self.entries if e is not editing for s in engine.spellings(e["word"])}
        for s in parts:
            if s in taken:
                return f"“{s}” is already in the list."
        rec = self.audio.Listener.recognizer
        if rec and not rec.supports(text):
            return "The speech model can't spell that word. Use only letters."
        return None

    def _word_text(self, title, text="", editing=None):
        text = self._ask(title, "Word or short phrase", text)
        if not text:
            return ""
        problem = self._word_problem(text, editing)
        if problem:
            QMessageBox.warning(self, "Voice Macro", problem)
            return ""
        return text

    def _add_word(self):
        text = self._word_text("Add word")
        if text:
            self.entries.append(store.new_word(text))
            self._save()
            self._fill_words(len(self.entries) - 1)

    def _edit_word(self):
        e = self.current
        text = e and self._word_text("Edit word", e["word"], e)
        if text and text != e["word"]:
            old, e["word"] = e["word"], text
            if old in self.checked:
                self.checked = self.checked - {old} | {text}
            self.hits[text] = self.hits.pop(old, 0)
            self._save()
            self._fill_words(self.words.currentRow())

    def _toggle_active(self):
        if self.current:
            self.current["active"] = not self.current["active"]
            self._save()
            self._fill_words(self.words.currentRow())

    def _delete_word(self):
        e = self.current
        if e and (not e["steps"] or self._confirm(f"Delete “{e['word']}” and its macro?")):
            row = self.words.currentRow()
            self.entries.pop(row)
            self.checked.discard(e["word"])
            self._save()
            self._fill_words(row)

    def _reset_hits(self):
        self.hits = {}
        self._fill_words(self.words.currentRow())

    # ---- macro ----------------------------------------------------------------------------
    def _set_threshold(self, value):
        if self.current:
            self.current["threshold"] = value / 100
            self.threshold_text.setText(f"{value / 100:.2f}")
            self._save()

    def _set_cooldown(self, value):
        if self.current:
            self.current["cooldown"] = round(value, 1)
            self._save()

    def _fill_steps(self, select=None):
        steps = self.current["steps"] if self.current else []
        self.steps.setRowCount(len(steps))
        for r, s in enumerate(steps):
            self.steps.setItem(r, 0, cell(str(r + 1)))
            self.steps.setItem(r, 1, cell(macro.describe(s), Qt.AlignLeft))
        if select is not None and steps:
            self.steps.selectRow(max(0, min(select, len(steps) - 1)))
        self._update_buttons()

    def _update_buttons(self):
        e, row = self.current, self.steps.currentRow()
        n = len(e["steps"]) if e else 0
        for b in (self.b_active, self.b_edit, self.b_del, self.threshold, self.cooldown,
                  self.s_add):
            b.setEnabled(bool(e))
        self.b_active.setText("Deactivate" if e and e["active"] else "Activate")
        for b in (self.s_edit, self.s_del):
            b.setEnabled(0 <= row < n)
        self.s_up.setEnabled(0 < row < n)
        self.s_down.setEnabled(0 <= row < n - 1)
        self.s_try.setEnabled(n > 0)
        others = self.checked - ({e["word"]} if e else set())
        self.apply.setEnabled(bool(e and others))
        self.words.horizontalHeaderItem(0).setText(
            "☑" if self.entries and len(self.checked) == len(self.entries) else "☐")

    def _step_dialog(self, step):
        d = StepDialog(self, step)
        return d.result_step if d.exec() == QDialog.Accepted else None

    def _add_step(self, kind):
        step = self._step_dialog({"type": kind})
        if step:
            row = self.steps.currentRow()
            at = row + 1 if row >= 0 else len(self.current["steps"])
            self.current["steps"].insert(at, step)
            self._save()
            self._fill_steps(at)

    def _edit_step(self):
        row = self.steps.currentRow()
        if self.current and 0 <= row < len(self.current["steps"]):
            step = self._step_dialog(self.current["steps"][row])
            if step:
                self.current["steps"][row] = step
                self._save()
                self._fill_steps(row)

    def _delete_step(self):
        row = self.steps.currentRow()
        del self.current["steps"][row]
        self._save()
        self._fill_steps(row)

    def _move_step(self, by):
        steps, row = self.current["steps"], self.steps.currentRow()
        steps[row], steps[row + by] = steps[row + by], steps[row]
        self._save()
        self._fill_steps(row + by)

    def _apply_to_checked(self):
        source = self.current
        targets = [e for e in self.entries if e["word"] in self.checked and e is not source]
        full = [e["word"] for e in targets if e["steps"]]
        if full and not self._confirm(f"Replace the current macro of {', '.join(full)}?"):
            return
        for e in targets:
            e["steps"] = copy.deepcopy(source["steps"])
        self._save()
        self.log(f"Macro of “{source['word']}” applied to {len(targets)} "
                 f"word{'s' if len(targets) != 1 else ''}", GREEN)

    def _try(self):
        e = self.current
        if self.runner.start(e["steps"], lambda err, n=e["word"]: self.bridge.macro_done.emit(n, err),
                             delay=2):
            self.log(f"Trying the macro of “{e['word']}” in 2 s")
        else:
            self.log("A macro is already running.", AMBER)

    def _on_macro_done(self, word, error):
        if error == "stopped":
            self.log(f"Macro of “{word}” stopped", AMBER)
        elif error:
            self.log(f"Macro of “{word}” failed at {error}", RED)

    # ---- listening ------------------------------------------------------------------------
    def _snapshot(self):
        p = self.store.profile
        return [e["word"] for e in list(p["words"]) if e["active"]], p["language"], p["sentences"]

    def toggle(self):
        if self.listener:
            self.again = False
            self.listener.stop()
            self.runner.stop()  # F7 also stops a running macro and releases its keys
            self._status("Stopping", "")
            return
        self.listen.setText("■ Stop (F7)")
        self._mark_listening(True)
        self._status("Starting", "Opening the speech model")
        self.listener = self.listener_class(store.MODEL_DIR, self.store.data["device"],
                                            self._snapshot, self.bridge)
        self.listener.start()

    def _mark_listening(self, on):
        self.listen.setProperty("on", on)
        self.listen.style().unpolish(self.listen)
        self.listen.style().polish(self.listen)

    def _on_state(self, text, fraction):
        percent = f" {fraction:.0%}" if fraction else ""
        self._status(text + percent, "About 490 MB, only the first time"
                     if "Downloading" in text else "This takes a moment")

    def _on_ready(self):
        self._status("Listening", "F7 stops listening and any running macro")
        self.log("Listening started", GREEN)
        if not any(e["active"] for e in self.entries):
            self.log("No active words yet. Everything heard is still shown here.", AMBER)
        rec = self.audio.Listener.recognizer
        for e in self.entries:
            if rec and not rec.supports(e["word"]):
                self.log(f"The speech model can't spell “{e['word']}”, so it can't be detected.", RED)

    def _on_level(self, v):
        self.level.set(v)

    def _on_error(self, text):
        self.log(text, RED)

    def _on_end(self):
        self.listener = None
        self.level.set(0)
        self.listen.setText("▶ Listen (F7)")
        self._mark_listening(False)
        self._status("Ready", "F7 starts and stops, also from inside a game")
        if self.again:
            self.again = False
            self.toggle()
        else:
            self.log("Listening stopped")

    def _on_heard(self, text, scores, seconds):
        if not self.listener:
            return
        found = decide(text, scores, self.entries, self.store.profile["sentences"])
        heard = f"“{text}”" if engine.normalize(text) else "Sound"
        if not found:
            best = max(scores, key=scores.get, default=None)
            close = f", closest {best} {scores[best]:.2f}" if best and scores[best] >= 0.05 else ""
            self.log(f"{heard}: no match{close}", GREY)
            return
        for e, score in found:
            word = e["word"]
            self.hits[word] = self.hits.get(word, 0) + 1
            shown = f"{score:.2f}" if score is not None else "in a sentence"
            result, color = self._trigger(e)
            self.log(f"{word} ({shown}): {result}", color)
        self.filling = True
        for r, e in enumerate(self.entries):
            self.words.item(r, 3).setText(str(self.hits.get(e["word"], 0)))
        self.filling = False

    def _trigger(self, e):
        word, now = e["word"], time.monotonic()
        if self.store.data["test_mode"]:
            return "detected, test mode", GREEN
        if not e["steps"]:
            return "detected, no macro", AMBER
        if now - self.last_hit.get(word, -1e9) < e["cooldown"]:
            return "detected, still in cooldown", AMBER
        if not self.runner.start(copy.deepcopy(e["steps"]),
                                 lambda err: self.bridge.macro_done.emit(word, err)):
            return "detected, but another macro is running", AMBER
        self.last_hit[word] = now
        return "macro run", GREEN

    def closeEvent(self, event):
        self.again = False
        self.runner.stop()
        self.runner.join(1)  # lets a held key be released
        if self.listener:
            self.listener.stop()
            self.listener.join(3)
        self._save()
        event.accept()


def main():
    if winio.WINDOWS:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VoiceMacro")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(_stylesheet())
    window = MainWindow()
    window.show()
    return app.exec()
