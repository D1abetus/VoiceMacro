"""Microphone capture and the recognition thread."""
import queue
import threading
import time

import numpy as np
import sounddevice as sd

from . import engine


def input_devices():
    """Names of the inputs, without the duplicates other Windows audio systems add."""
    apis = sd.query_hostapis()
    wasapi = next((i for i, a in enumerate(apis) if "WASAPI" in a["name"]), None)
    return [d["name"] for d in sd.query_devices()
            if d["max_input_channels"] > 0 and wasapi in (None, d["hostapi"])]


def refresh_devices():
    sd._terminate()  # PortAudio only looks for devices when it starts
    sd._initialize()


def _find(name):
    apis = sd.query_hostapis()
    wasapi = next((i for i, a in enumerate(apis) if "WASAPI" in a["name"]), None)
    if not name:
        return apis[wasapi]["default_input_device"] if wasapi is not None else None
    for i, d in enumerate(sd.query_devices()):
        if d["name"] == name and d["max_input_channels"] > 0 and wasapi in (None, d["hostapi"]):
            return i
    raise RuntimeError(f"Input device not found: {name}")


class Listener(threading.Thread):
    """Events: on_state(text, fraction), on_ready(), on_level(0..1),
    on_heard(text, scores, seconds), on_error(text), on_end()."""

    recognizer = None  # kept loaded between listens

    def __init__(self, model_dir, device, get_words, events):
        super().__init__(daemon=True)
        self.model_dir, self.device = model_dir, device
        self.get_words, self.ev = get_words, events
        self.stopping = threading.Event()
        self.audio = queue.Queue()

    def stop(self):
        self.stopping.set()

    def run(self):
        try:
            self._listen()
        except engine.Cancelled:
            pass
        except sd.PortAudioError as e:
            self.ev.on_error(f"The input device could not be opened: {e}. Check that Windows "
                             "privacy settings let desktop apps use the microphone.")
        except Exception as e:
            self.ev.on_error(str(e) or type(e).__name__)
        finally:
            self.ev.on_end()

    def _open(self):
        index = _find(self.device)
        if index == -1:
            raise RuntimeError("No microphone found. Connect one and press Refresh.")
        info = sd.query_devices(index, "input")
        extra = None
        if "WASAPI" in sd.query_hostapis(info["hostapi"])["name"]:
            extra = sd.WasapiSettings(auto_convert=True)  # Windows resamples to 16 kHz
        channels = 1 if extra or info["max_input_channels"] == 1 else 2

        def callback(data, frames, when, status):
            self.audio.put(data.mean(axis=1))

        return sd.InputStream(samplerate=engine.RATE, blocksize=engine.Segmenter.BLOCK,
                              device=index, channels=channels, dtype="float32",
                              extra_settings=extra, callback=callback)

    def _listen(self):
        if Listener.recognizer is None:
            if not engine.model_ready(self.model_dir):
                engine.download_model(self.model_dir, self.ev.on_state, self.stopping.is_set)
            self.ev.on_state("Loading speech model", 0)
            Listener.recognizer = engine.Recognizer(self.model_dir)
        rec, seg = Listener.recognizer, engine.Segmenter()
        words, language, _ = self.get_words()
        rec.recognize(np.zeros(engine.RATE, np.float32), words, language)  # warm up
        if self.stopping.is_set():
            return
        with self._open() as stream:
            self.ev.on_ready()
            peak, shown, last = 0.0, 0.0, time.monotonic()
            while not self.stopping.is_set():
                try:
                    block = self.audio.get(timeout=0.2)
                except queue.Empty:
                    if not stream.active or time.monotonic() - last > 5:
                        raise RuntimeError("The input device stopped sending sound.") from None
                    continue
                last = time.monotonic()
                peak = max(peak, float(np.abs(block).max()))
                if last - shown > 0.05:
                    self.ev.on_level(peak)
                    peak, shown = 0.0, last
                utterance = seg.push(block.astype(np.float32))
                if utterance is None:
                    continue
                words, language, _ = self.get_words()
                text, scores = rec.recognize(utterance, words, language)
                self.ev.on_heard(text, scores, time.monotonic() - last)
