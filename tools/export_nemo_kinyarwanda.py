"""Export NVIDIA's Kinyarwanda Conformer-CTC (CC-BY-4.0, ~120M params,
~16% WER on Common Voice) to ONNX for fast offline CPU recognition.

Run once on any machine with internet (Google Colab works well):

    pip install "nemo_toolkit[asr]" onnxruntime
    python tools/export_nemo_kinyarwanda.py

Then copy the models/rw-conformer-ctc folder to the church laptop.
"""
import json
import sys
from pathlib import Path

import nemo.collections.asr as nemo_asr
from onnxruntime.quantization import QuantType, quantize_dynamic

out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "models" / "rw-conformer-ctc")
out.mkdir(parents=True, exist_ok=True)
model = nemo_asr.models.ASRModel.from_pretrained("nvidia/stt_rw_conformer_ctc_large")
model.preprocessor.featurizer.dither = 0.0
model.preprocessor.featurizer.pad_to = 0
model.export(str(out / "model.onnx"))

tokens = list(model.tokenizer.vocab) if hasattr(model, "tokenizer") else list(model.decoder.vocabulary)
with open(out / "vocab.txt", "w", encoding="utf-8") as f:
    for i, tok in enumerate([*tokens, "<blk>"]):
        f.write(f"{tok} {i}\n")
(out / "config.json").write_text(json.dumps(
    {"model_type": "nemo-conformer-ctc", "features_size": 80, "subsampling_factor": 4}))
quantize_dynamic(str(out / "model.onnx"), str(out / "model.int8.onnx"), weight_type=QuantType.QUInt8)
print(f"Saved to {out}. In data/config.json set \"asr\": {{\"onnx_quantization\": \"int8\"}} for the faster int8 model.")
