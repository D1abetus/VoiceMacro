"""Speech engine.

Instead of only transcribing and comparing text, every listed word is scored directly
against the audio with the transducer model. That is much more reliable for single words
than free transcription, and lets the word list work as the vocabulary.
"""
import difflib
import functools
import hashlib
import os
import re
import tarfile
import unicodedata
import urllib.request
import wave
from pathlib import Path

import numpy as np
import onnxruntime as ort

from .updater import ssl_context

RATE = 16000
FRAME = 1280            # audio samples per encoder output frame
BLANK = 8192
VOCAB = 8193            # tokens + blank; the remaining joiner outputs are durations 0-4
MAX_WORD_SECONDS = 3.5  # longer utterances are only searched as text
ASSETS = Path(__file__).parent / "assets"

MODEL_NAME = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
             + MODEL_NAME + ".tar.bz2")
MODEL_SHA256 = "45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d"
MODEL_FILES = ("encoder.int8.onnx", "encoder.int8.weights", "decoder.int8.onnx",
               "joiner.int8.onnx", "tokens.txt", "bpe.vocab")

# A short spoken prompt in front of the audio steers the multilingual model to Finnish.
# In testing it helped Finnish and hurt English. `scale` is how many log-likelihood units
# below free transcription bring the match score from 1 to 0.
LANGUAGES = {
    "English": {"prompt": None, "scale": 10.0},
    "Finnish": {"prompt": "prompt_fi.wav", "scale": 20.0},
}


class Cancelled(Exception):
    pass


def model_ready(folder):
    return all((Path(folder) / f).is_file() for f in MODEL_FILES)


def download_model(folder, progress, cancelled=lambda: False):
    """Download, verify and unpack the model. progress(text, fraction)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / "model.tar.bz2.part"
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=30, context=ssl_context()) as src, \
                open(archive, "wb") as dst:
            total = int(src.headers.get("Content-Length") or 0)
            done = 0
            while chunk := src.read(1 << 20):
                if cancelled():
                    raise Cancelled
                dst.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                progress("Downloading speech model", done / total if total else 0)
        if digest.hexdigest() != MODEL_SHA256:
            raise RuntimeError("The downloaded speech model is damaged. Try again.")
        with tarfile.open(archive, "r:bz2") as tar:
            count = 0
            for member in tar:
                name = os.path.basename(member.name)
                if not member.isfile() or name not in MODEL_FILES:
                    continue
                part = folder / (name + ".part")
                with tar.extractfile(member) as src, open(part, "wb") as dst:
                    while chunk := src.read(1 << 22):
                        if cancelled():
                            raise Cancelled
                        dst.write(chunk)
                os.replace(part, folder / name)
                count += 1
                progress("Unpacking speech model", count / len(MODEL_FILES))
        if not model_ready(folder):
            raise RuntimeError("The speech model archive is incomplete.")
    finally:
        archive.unlink(missing_ok=True)


def normalize(text):
    text = unicodedata.normalize("NFC", text).lower()
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def spellings(word):
    """'kala, kalaa' is one word with two accepted spellings."""
    return [s for s in (normalize(p) for p in word.split(",")) if s]


def _mel_filters(n=128, nfft=512):
    def to_mel(f):
        return f * 3 / 200 if f < 1000 else 15 + np.log(f / 1000) / (np.log(6.4) / 27)

    mels = np.linspace(0, to_mel(RATE / 2), n + 2)
    pts = np.where(mels < 15, mels * 200 / 3, 1000 * np.exp((mels - 15) * np.log(6.4) / 27))
    ramps = pts[:, None] - np.linspace(0, RATE / 2, nfft // 2 + 1)[None]
    width = np.diff(pts)[:, None]
    tri = np.maximum(0, np.minimum(-ramps[:-2] / width[:-1], ramps[2:] / width[1:]))
    return (tri * (2 / (pts[2:] - pts[:-2]))[:, None]).astype(np.float32)


_FILTERS = _mel_filters()
_WINDOW = np.zeros(512, np.float32)
_WINDOW[56:456] = np.hanning(400)


def _features(x):
    x = np.pad(np.concatenate([x[:1], x[1:] - 0.97 * x[:-1]]), 256)
    frames = np.lib.stride_tricks.sliding_window_view(x, 512)[::160] * _WINDOW
    mel = np.log(_FILTERS @ (np.abs(np.fft.rfft(frames, axis=1)).T ** 2) + 2 ** -24)
    mel = (mel - mel.mean(1, keepdims=True)) / (mel.std(1, ddof=1, keepdims=True) + 1e-5)
    return mel.astype(np.float32)


class Recognizer:
    def __init__(self, folder):
        folder = Path(folder)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))
        opts.add_session_config_entry("session.disable_prepacking", "1")  # about 0.7 GB less RAM
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.encoder, self.decoder, self.joiner = (
            ort.InferenceSession(str(folder / f"{n}.int8.onnx"), opts,
                                 providers=["CPUExecutionProvider"])
            for n in ("encoder", "decoder", "joiner"))
        self.tokens = [line.rsplit(" ", 1)[0]
                       for line in (folder / "tokens.txt").read_text("utf-8").split("\n") if line]
        self.ids = {t: i for i, t in enumerate(self.tokens)}
        self.merges = {}
        for line in (folder / "bpe.vocab").read_text("utf-8").split("\n"):
            if "\t" in line:
                piece, score = line.split("\t")
                self.merges[piece] = float(score)
        self.foreign = np.zeros(VOCAB, bool)
        for i, t in enumerate(self.tokens[:BLANK]):
            self.foreign[i] = any(c.isalpha() and "LATIN" not in unicodedata.name(c, "")
                                  for c in t.replace("▁", ""))
        self.prompts = {}

    # ---- text -------------------------------------------------------------------------
    def encode_text(self, text):
        parts = list("▁" + text.replace(" ", "▁"))
        while True:
            pairs = [(self.merges[a + b], -i) for i, (a, b) in enumerate(zip(parts, parts[1:]))
                     if a + b in self.merges]
            if not pairs:
                break
            i = -max(pairs)[1]
            parts[i:i + 2] = [parts[i] + parts[i + 1]]
        if any(p not in self.ids for p in parts):
            return None
        return tuple(self.ids[p] for p in parts)

    def supports(self, word):
        parts = spellings(word)
        return bool(parts) and all(self.encode_text(s) for s in parts)

    @functools.lru_cache(maxsize=4096)
    def _variants(self, word):
        out = []
        for s in spellings(word):
            for cased in dict.fromkeys((s, s.capitalize())):
                for end in ("", "."):
                    ids = self.encode_text(cased + end)
                    if ids:
                        out.append(ids)
        return out

    # ---- network ----------------------------------------------------------------------
    def _encode(self, audio):
        f = _features(audio)
        out, n = self.encoder.run(None, {"audio_signal": f[None],
                                         "length": np.array([f.shape[1]], np.int64)})
        return out[:, :, :n[0]]

    @functools.lru_cache(maxsize=8192)
    def _predict(self, prefix):
        """Prediction network output after each token of prefix, starting from nothing."""
        ids = np.array([[BLANK, *prefix]], np.int32)
        zero = np.zeros((2, 1, 640), np.float32)
        names = [i.name for i in self.decoder.get_inputs()]
        return self.decoder.run(None, dict(zip(names, (
            ids, np.array([ids.shape[1]], np.int32), zero, zero))))[0]

    def _join(self, enc, dec):
        out = self.joiner.run(None, {"encoder_outputs": enc, "decoder_outputs": dec})[0][0]
        logits, dur = out[..., :VOCAB], out[..., VOCAB:]

        def log_norm(v):
            top = v.max(-1, keepdims=True)
            return top + np.log(np.exp(v - top).sum(-1, keepdims=True))

        return logits, log_norm(logits), dur - log_norm(dur)

    def _prompt(self, language):
        if language not in self.prompts:
            audio, ctx = np.zeros(0, np.float32), ()
            name = LANGUAGES[language]["prompt"]
            if name:
                with wave.open(str(ASSETS / name)) as w:
                    pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16)
                audio = np.concatenate([pcm.astype(np.float32) / 32768,
                                        np.zeros(int(0.3 * RATE), np.float32)])
                audio = audio[:len(audio) // FRAME * FRAME]
                ctx = self._greedy(self._encode(audio), ())
            self.prompts[language] = audio, ctx
        return self.prompts[language]

    def _greedy(self, enc, ctx):
        ids, t, stay = (), 0, 0
        while t < enc.shape[2]:
            logits, _, dur = self._join(enc[:, :, t:t + 1], self._predict(ctx + ids)[:, :, -1:])
            best = int(np.where(self.foreign, -np.inf, logits[0, 0]).argmax())
            step = int(dur[0, 0].argmax())
            if best != BLANK:
                ids += (best,)
                stay += 1
            if best == BLANK or stay > 5:
                step = max(step, 1)
            if step:
                stay = 0
            t += step
        return ids

    def _score(self, enc, ctx, sequences):
        """Log-likelihood of each token sequence, summed over all alignments."""
        prefixes = {}
        width = max(map(len, sequences)) + 1
        index = np.zeros((len(sequences), width), int)
        nxt = np.full((len(sequences), width), -1)
        for k, seq in enumerate(sequences):
            for u in range(len(seq) + 1):
                index[k, u] = prefixes.setdefault(seq[:u], len(prefixes))
                if u < len(seq):
                    nxt[k, u] = seq[u]
        states = np.concatenate([self._predict(ctx + p)[:, :, -1:] for p in prefixes], 2)
        frames, n = enc.shape[2], len(prefixes)
        blank = np.empty((frames, n))
        dur = np.empty((frames, n, 5))
        token = np.full((frames,) + index.shape, -np.inf)
        used = np.arange(width)[None] <= np.array([len(s) for s in sequences])[:, None]
        for a in range(0, n, 64):  # in blocks, because the joiner output is large
            logits, norm, d = self._join(enc, states[:, :, a:a + 64])
            blank[:, a:a + 64] = logits[..., BLANK] - norm[..., 0]
            dur[:, a:a + 64] = d
            k, u = np.nonzero((nxt >= 0) & (index >= a) & (index < a + 64))
            j = index[k, u] - a
            token[:, k, u] = logits[:, j, nxt[k, u]] - norm[:, j, 0]
        blank = np.where(used, blank[:, index], -np.inf)
        dur = dur[:, index]
        alpha = np.full((frames + 5,) + index.shape, -np.inf)
        alpha[0, :, 0] = 0
        for t in range(frames):
            now = alpha[t]
            for u in range(width - 1):
                now[:, u + 1] = np.logaddexp(now[:, u + 1],
                                             now[:, u] + token[t, :, u] + dur[t, :, u, 0])
            for d in range(1, 5):
                ahead = alpha[t + d]
                ahead[:] = np.logaddexp(ahead, now + blank[t] + dur[t, :, :, d])
                ahead[:, 1:] = np.logaddexp(ahead[:, 1:],
                                            (now + token[t] + dur[t, :, :, d])[:, :-1])
        final = np.logaddexp.reduce(alpha[frames:], 0)
        return final[np.arange(len(sequences)), [len(s) for s in sequences]]

    # ---- public -----------------------------------------------------------------------
    def recognize(self, audio, words, language):
        """Return (text, {word: match 0..1}) for one utterance (16 kHz mono float32)."""
        prompt, ctx = self._prompt(language)
        enc = self._encode(np.concatenate([prompt, audio]))[:, :, len(prompt) // FRAME:]
        ids = self._greedy(enc, ctx)
        text = "".join(self.tokens[i] for i in ids).replace("▁", " ").strip()
        scores = {w: 0.0 for w in words}
        if words and len(audio) <= MAX_WORD_SECONDS * RATE:
            sequences, owner = [ids, ()], [None, None]
            for w in words:
                for v in self._variants(w):
                    sequences.append(v)
                    owner.append(w)
            s = self._score(enc, ctx, sequences)
            free = np.logaddexp(s[0], s[1])
            for w in words:
                mine = [s[i] for i, o in enumerate(owner) if o == w]
                if mine:
                    ratio = np.logaddexp.reduce(mine) - free
                    scores[w] = float(np.clip(1 + ratio / LANGUAGES[language]["scale"], 0, 1))
        plain = normalize(text)
        for w in words:
            scores[w] = max(scores[w], _text_match(plain, w))
        return text, scores


def _text_match(plain, word):
    """What the transcript alone says: exact, or a near miss of a long word."""
    best = 0.0
    for s in spellings(word):
        if plain == s:
            return 0.9
        a, b = plain.replace(" ", ""), s.replace(" ", "")
        if len(b) >= 7:
            ratio = difflib.SequenceMatcher(None, a, b).ratio()
            if ratio >= 0.88:
                best = max(best, 0.85 * ratio)
    return best


def words_in_sentence(text, words):
    """Listed words that occur as whole words in the text, in spoken order."""
    padded = f" {normalize(text)} "
    found = []
    for w in words:
        at = [padded.find(f" {s} ") for s in spellings(w)]
        at = [a for a in at if a >= 0]
        if at:
            found.append((min(at), w))
    return [w for _, w in sorted(found)]


class Segmenter:
    """Cuts a 16 kHz stream into utterances with the Silero voice activity model."""
    BLOCK = 512

    def __init__(self, silence=0.35, max_seconds=12.0, min_voiced=5):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        self.net = ort.InferenceSession(str(ASSETS / "silero_vad.onnx"), opts,
                                        providers=["CPUExecutionProvider"])
        self.min_blocks = min_voiced
        self.end_blocks = round(silence * RATE / self.BLOCK)
        self.max_blocks = int(max_seconds * RATE / self.BLOCK)
        self.h = self.c = np.zeros((2, 1, 64), np.float32)
        self.pre, self.speech, self.voiced, self.quiet = [], None, 0, 0

    def push(self, block):
        """Feed 512 samples. Returns a finished utterance or None."""
        prob, self.h, self.c = self.net.run(None, {"x": block[None], "h": self.h, "c": self.c})
        prob = float(prob[0, 0])
        if self.speech is None:
            self.pre = (self.pre + [block])[-10:]
            if prob > 0.5:
                self.speech, self.voiced, self.quiet = self.pre, 1, 0
                self.pre = []
            return None
        self.speech.append(block)
        if prob > 0.35:
            self.voiced += 1
            self.quiet = 0
        else:
            self.quiet += 1
        if self.quiet >= self.end_blocks or len(self.speech) >= self.max_blocks:
            done, voiced = self.speech, self.voiced
            self.speech, self.pre = None, done[-4:]
            if voiced >= self.min_blocks and max(np.abs(b).max() for b in done) > 0.006:
                return np.concatenate(done)
        return None
