"""Compare offline speech models on held-out clips, on the church laptop (CPU).

    python tools/eval_asr.py data/training/umurongo-train.zip models/rw-conformer-ctc models/rw-conformer-ctc-new

Prints word error rate and how often the app finds the right verse reference,
for each model folder, on the test clips (voices the training never heard).
"""
from __future__ import annotations

import io
import json
import sys
import time
import wave
import zipfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from umurongo.refparser import find_references  # noqa: E402


def wer(ref: str, hyp: str) -> tuple[int, int]:
    r, h = ref.split(), hyp.split()
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)], len(r)


def refs(t: str):
    return [(x.osis, x.chapter, x.verse, x.verse_end) for x in find_references(t)[0]]


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    import onnx_asr
    z = zipfile.ZipFile(sys.argv[1])
    rows = [json.loads(x) for x in z.read("test_manifest.json").decode().splitlines() if x.strip()]
    audio = []
    for r in rows:
        with wave.open(io.BytesIO(z.read(r["audio_filepath"]))) as w:
            audio.append(np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768)
    for model_dir in sys.argv[2:]:
        quant = "int8" if (Path(model_dir) / "model.int8.onnx").exists() else None
        m = onnx_asr.load_model("nemo-conformer-ctc", model_dir, quantization=quant)
        errs = words = ok = n_ref = 0
        wrong = []
        t0 = time.time()
        for r, a in zip(rows, audio):
            h = m.recognize(a, sample_rate=16000)
            e, n = wer(r["text"], h)
            errs, words = errs + e, words + n
            if r.get("ref"):
                n_ref += 1
                if refs(h) == refs(r["text"]):
                    ok += 1
                else:
                    wrong.append((r["text"], h))
        print(f"\n{model_dir} ({quant or 'fp32'}): WER {100 * errs / max(1, words):.1f}%  "
              f"verse refs right {100 * ok / max(1, n_ref):.1f}% of {n_ref}  ({time.time() - t0:.0f}s for {len(rows)} clips)")
        for t, h in wrong[:8]:
            print(f"   said: {t}\n   heard: {h}")


if __name__ == "__main__":
    main()
