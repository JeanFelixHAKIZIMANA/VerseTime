"""Pack recorded clips into a training set for tools/finetune_nemo.py.

Sources:
  1. Clips recorded at http://127.0.0.1:<port>/record  (data/training/clips/<speaker>/)
  2. Real sermon audio saved by "Save speech recordings" (data/recordings/<time>/),
     after a person has corrected the transcript (step A below).

A) Prepare sermon clips for correction (once per batch of recordings):
       python tools/build_training_set.py --export-sermons
   This writes data/training/sermons_to_correct.tsv. Open it in Excel or Notepad,
   fix the "corrected" column so it is exactly what was said (number words as
   words, e.g. "Yohana gatatu kabiri"), and clear it for clips to leave out.

B) Build the set:
       python tools/build_training_set.py
   -> data/training/umurongo-train.zip with wavs + train/val/test manifests.

Test clips come from speakers held out entirely (when there are 3 or more), so
the score shows how the model does on a voice it never heard.

The zip holds Bible text read aloud: upload it to Kaggle/Colab as a PRIVATE
dataset only. Never publish it.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import wave
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from umurongo.textutil import asr_transcript  # noqa: E402

DATA = ROOT / "data"


def wav_seconds(p: Path) -> float:
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


def recorded_clips(train: Path) -> list[dict]:
    out = []
    for tsv in sorted((train / "clips").glob("*/clips.tsv")):
        spk = tsv.parent.name
        last: dict[str, dict] = {}
        for line in tsv.read_text(encoding="utf-8").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2 and (tsv.parent / f"{parts[0]}.wav").exists():
                last[parts[0]] = {"wav": tsv.parent / f"{parts[0]}.wav", "text": parts[1], "speaker": spk,
                                  "ref": parts[2] if len(parts) > 2 else "", "prompt": parts[0]}
        out += last.values()
    return out


def export_sermons(train: Path) -> None:
    rows = []
    for tsv in sorted((DATA / "recordings").glob("*/transcripts.tsv")):
        for line in tsv.read_text(encoding="utf-8").splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and (tsv.parent / parts[0]).exists():
                rel = (tsv.parent / parts[0]).relative_to(DATA)
                rows.append([str(rel).replace("\\", "/"), parts[1], parts[2], parts[2]])
    out = train / "sermons_to_correct.tsv"
    old = {}
    if out.exists():   # keep corrections already made
        with open(out, encoding="utf-8") as f:
            for r in csv.reader(f, delimiter="\t"):
                if len(r) >= 4:
                    old[r[0]] = r[3]
    train.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["audio", "engine", "model_heard", "corrected"])
        for r in rows:
            r[3] = old.get(r[0], r[3])
            w.writerow(r)
    print(f"{len(rows)} sermon clips -> {out}\nFix the 'corrected' column, then run this tool again without --export-sermons.")


def sermon_clips(train: Path) -> list[dict]:
    f = train / "sermons_to_correct.tsv"
    if not f.exists():
        return []
    out = []
    with open(f, encoding="utf-8") as fh:
        for r in list(csv.reader(fh, delimiter="\t"))[1:]:
            if len(r) >= 4 and r[3].strip() and (DATA / r[0]).exists():
                out.append({"wav": DATA / r[0], "text": asr_transcript(r[3]), "speaker": "sermon-" + Path(r[0]).parent.name,
                            "ref": "", "prompt": r[0]})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--export-sermons", action="store_true", help="write sermons_to_correct.tsv and stop")
    ap.add_argument("--test-speakers", default="", help="comma-separated speakers to hold out for testing")
    ap.add_argument("--out", default=str(DATA / "training" / "umurongo-train.zip"))
    a = ap.parse_args()
    train = DATA / "training"
    if a.export_sermons:
        return export_sermons(train)

    clips = [c for c in recorded_clips(train) + sermon_clips(train) if c["text"]]
    for c in clips:
        c["duration"] = round(wav_seconds(c["wav"]), 3)
    clips = [c for c in clips if 0.5 <= c["duration"] <= 30]
    if not clips:
        sys.exit("No clips yet. Record some at /record first.")

    rnd = random.Random(1)
    speakers = sorted({c["speaker"] for c in clips if not c["speaker"].startswith("sermon-")})
    test_spk = set(filter(None, a.test_speakers.split(","))) or (
        {rnd.choice(speakers)} if len(speakers) >= 3 else set())
    split = {"train": [], "val": [], "test": []}
    for c in clips:
        if c["speaker"] in test_spk:
            split["test"].append(c)
        # same prompt never in both train and val: split by prompt id
        elif sum(map(ord, c["prompt"])) % 10 == 0:
            split["val"].append(c)
        else:
            split["train"].append(c)
    if not split["test"]:   # few speakers: hold out prompts instead
        split["test"], split["val"] = split["val"][::2], split["val"][1::2]

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, items in split.items():
            lines = []
            for i, c in enumerate(items):
                arc = f"audio/{c['speaker']}/{c['wav'].parent.name}_{c['wav'].name}"
                z.write(c["wav"], arc)
                lines.append(json.dumps({"audio_filepath": arc, "duration": c["duration"], "text": c["text"],
                                         "ref": c["ref"], "speaker": c["speaker"]}, ensure_ascii=False))
            z.writestr(f"{name}_manifest.json", "\n".join(lines) + "\n")
        # the training script and the app's reference parser, so the notebook needs nothing else
        for f in ["tools/finetune_nemo.py", "umurongo/__init__.py", "umurongo/books.py",
                  "umurongo/refparser.py", "umurongo/textutil.py"]:
            z.write(ROOT / f, "code/" + f)
    mins = {k: round(sum(c["duration"] for c in v) / 60, 1) for k, v in split.items()}
    print(f"{out}: " + ", ".join(f"{k} {len(v)} clips / {mins[k]} min" for k, v in split.items()))
    print(f"speakers: {len(speakers)} (+{len({c['speaker'] for c in clips}) - len(speakers)} sermon sessions); "
          f"test speakers: {', '.join(sorted(test_spk)) or 'none (held-out prompts)'}")
    print("Upload this zip to Kaggle as a PRIVATE dataset, then run notebooks/finetune_kaggle.ipynb.")


if __name__ == "__main__":
    main()
