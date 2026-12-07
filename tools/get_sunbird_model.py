"""Download the Sunbird faster-whisper model (Whisper large-v3 fine-tuned on 51
African languages incl. Kinyarwanda, Apache-2.0) into models/whisper-rw.

Needs internet once. The model is public but gated: first accept its terms at
https://huggingface.co/Sunbird/faster-whisper-51-african-languages and log in
with `hf auth login` (or set HF_TOKEN).

Best with an NVIDIA GPU. On a CPU-only laptop it is slow (large-v3); prefer
tools/convert_whisper.py with a whisper-small Kinyarwanda model, or
tools/export_nemo_kinyarwanda.py.
"""
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "models" / "whisper-rw")
snapshot_download("Sunbird/faster-whisper-51-african-languages", local_dir=out)
print(f"Saved to {out}. Restart Umurongo; it will find the model automatically.")
