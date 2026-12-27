"""Recall / false trigger benchmark over recorded clips: python bench.py MODEL_DIR clips.pkl Language"""
import pickle, sys, time
import numpy as np
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent))
from voicemacro.engine import Recognizer, Segmenter
r = Recognizer(sys.argv[1]); C = pickle.load(open(sys.argv[2], "rb")); lang = sys.argv[3]
words = sorted({c[1] for c in C if c[1]}); th = .6
hit = wrong = false = seg_bad = 0; T = []; pos = sum(1 for c in C if c[1])
r.recognize(np.zeros(16000, np.float32), words, lang)
for _, w, said, x in C:
    s = Segmenter(); x = np.concatenate([np.random.default_rng(0).normal(0,.001,16000), x, np.random.default_rng(1).normal(0,.001,16000)]).astype(np.float32); u = []
    for i in range(0, len(x) - 511, 512):
        o = s.push(x[i:i + 512])
        if o is not None: u.append(o)
    if len(u) != 1: seg_bad += 1
    got = set()
    for a in u:
        t = time.time(); text, sc = r.recognize(a, words, lang); T.append(time.time() - t)
        b = max(sc, key=sc.get)
        if sc[b] >= th: got.add(b)
    if w: hit += w in got; wrong += bool(got - {w}); (got-{w}) and print('  WRONG', said, got, [len(a)/16000 for a in u], [float(abs(a).max()) for a in u])
    else: false += bool(got); 
    if w and w not in got or not w and got: print("  ", said, got, [round(v,2) for v in sorted(sc.values())[-2:]] if u else "no speech", text if u else "")
import resource
print(lang, f"recall {hit}/{pos} wrong {wrong}/{pos} false {false}/{len(C)-pos} segments!=1 {seg_bad} median {np.median(T):.2f}s RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024}MB")
