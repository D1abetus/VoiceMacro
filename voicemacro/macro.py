"""Macro steps: description and execution."""
import random
import threading

from . import winio

TYPES = [("move", "Move mouse"), ("click", "Mouse click"), ("key", "Press a key"),
         ("hold", "Hold a key"), ("scroll", "Scroll"), ("front", "Bring window to front"),
         ("wait", "Wait")]
TITLES = dict(TYPES)
TAP = 0.05  # seconds a tapped key or button stays down; games miss shorter taps


def num(v):
    return f"{v:g}"


def describe(s):
    t = s["type"]
    if t == "move":
        return f"Move mouse to {s['x']}, {s['y']}"
    if t == "click":
        return f"{s['button'].capitalize()} click"
    if t == "key":
        return "Press " + "+".join(s.get("mods", []) + [s["label"]])
    if t == "hold":
        return f"Hold {'+'.join(s.get('mods', []) + [s['label']])} for {num(s['seconds'])} s"
    if t == "scroll":
        return f"Scroll {'up' if s['amount'] > 0 else 'down'} {abs(s['amount'])}"
    if t == "front":
        return f"Bring to front: {s['title']}" + (f" ({s['exe']})" if s.get("exe") else "")
    extra = f" (+ random 0–{num(s['random'])} s)" if s.get("random") else ""
    return f"Wait {num(s['seconds'])} s{extra}"


class Stopped(Exception):
    pass


class Runner:
    """Runs one macro at a time in its own thread."""

    def __init__(self, io=winio):
        self.io = io
        self._stop = threading.Event()
        self._thread = None

    @property
    def busy(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, steps, done, delay=0.0):
        """done(error_or_None) is called from the macro thread. False if one is running."""
        if self.busy:
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(list(steps), done, delay),
                                        daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop.set()

    def join(self, timeout=None):
        if self._thread:
            self._thread.join(timeout)

    def _sleep(self, seconds):
        if self._stop.wait(seconds):
            raise Stopped

    def _run(self, steps, done, delay):
        error = None
        try:
            self._sleep(delay)
            for i, s in enumerate(steps, 1):
                if self._stop.is_set():
                    raise Stopped
                try:
                    self._step(s)
                except OSError as e:
                    raise OSError(f"step {i}: {e}") from e
        except Stopped:
            error = "stopped"
        except Exception as e:
            error = str(e)
        done(error)

    def _press(self, s, seconds):
        down = []
        try:
            for vk in [winio.MODIFIERS[m] for m in s.get("mods", [])] + [s["vk"]]:
                self.io.key_event(vk, True)
                down.append(vk)
            self._sleep(seconds)
        finally:  # never leave a key stuck, also when stopped
            for vk in reversed(down):
                self.io.key_event(vk, False)

    def _step(self, s):
        t = s["type"]
        if t == "move":
            self.io.move(s["x"], s["y"])
        elif t == "click":
            self.io.button_event(s["button"], True)
            try:
                self._sleep(TAP)
            finally:
                self.io.button_event(s["button"], False)
        elif t == "key":
            self._press(s, TAP)
        elif t == "hold":
            self._press(s, s["seconds"])
        elif t == "scroll":
            self.io.scroll(s["amount"])
        elif t == "front":
            self.io.bring_to_front(s["title"], s.get("exe", ""))
        elif t == "wait":
            self._sleep(s["seconds"] + random.uniform(0, s.get("random", 0)))
