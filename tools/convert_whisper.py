"""Convert a Hugging Face (transformers) Whisper Kinyarwanda fine-tune to the
faster-whisper format, quantized to int8 so it runs on a modest laptop CPU.

    pip install "ctranslate2>=4" "transformers[torch]"
    python tools/convert_whisper.py mbazaNLP/Whisper-Small-Kinyarwanda

Other candidates: DigitalUmuganda/whisper_small_kinyarwanda, or your own
fine-tune. Check each model's licence and accept any gating terms on its
Hugging Face page first (`hf auth login`). If the model card says which
Whisper language token it was trained with, put it in data/config.json as
"asr": {"language": "<code>"}.
"""
import sys
from pathlib import Path

from ctranslate2.converters import TransformersConverter

repo = sys.argv[1] if len(sys.argv) > 1 else "mbazaNLP/Whisper-Small-Kinyarwanda"
out = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "models" / "whisper-rw")
TransformersConverter(repo, copy_files=["tokenizer.json", "preprocessor_config.json"],
                      load_as_float16=False).convert(str(out), quantization="int8", force=True)
print(f"Saved to {out}")
