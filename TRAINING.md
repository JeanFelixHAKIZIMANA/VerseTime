# Teaching the offline speech model church Kinyarwanda

Two different things make a spoken reference like **"Yohana gatatu kabiri"** (John 3:2) work:

| Part | What it does | How it is improved |
|---|---|---|
| **Reference parser** (`umurongo/refparser.py`) | Turns the *text* "yohana gatatu kabiri" into John 3:2 | Code rules. Cheap, instant, already handles bare numbers. |
| **Speech model** (`models/rw-conformer-ctc`) | Turns *sound* into the text "yohana gatatu kabiri" | Fine-tuning on recordings (this guide). |

If the transcript in the app shows the right words but no verse appears, it is a parser problem: send the
transcript line and it gets fixed in code. If the transcript shows the wrong words (e.g. "yohana ga tatu ka biri",
"yohana gatatu kabili", or a wrong book name), that is what training fixes.

## 1. Collect data

**A. Read prompts (fast, targeted).** Start the app, open **http://127.0.0.1:8765/record** (Advanced settings →
"Record voices to train…"). Each person types their name and reads the prompts aloud: references in every
common phrasing (`Yohana gatatu kabiri`, `Yohana igice cya gatatu umurongo wa kabiri`, `Abakorinto ya mbere
cumi na gatatu kane`, `Zaburi makumyabiri n'eshatu` …) plus church phrases. Space = record/stop, Enter = save.

- Aim for **10+ different voices** (men, women, young, old), **~150 clips each** (≈ 15 minutes per person).
  Voices matter more than hours from one person.
- Record with the **real church microphone / mixer** in the real room when you can.
- More or different prompts: `python tools/make_training_prompts.py data/bibles/<bible>.db -n 1000 --verses 300 -o data/training/prompts.tsv`
  (`--verses` adds verse text to read, which teaches Bible vocabulary).

**B. Real sermons (best quality).** Turn on Settings → Advanced → "Save speech recordings". Every piece of speech is
saved with what the model heard. Then:

```
python tools/build_training_set.py --export-sermons
```

Open `data/training/sermons_to_correct.tsv` in Excel, correct the `corrected` column to exactly what was said
(numbers as words), clear rows that are music/noise. One corrected sermon ≈ 30–40 minutes of the best possible data.

## 2. Build the training set

```
python tools/build_training_set.py
```

Creates `data/training/umurongo-train.zip` (audio, train/val/test lists, and the training code). One speaker is kept
out of training entirely and used to test, so scores reflect a voice the model never heard.

**Privacy / licence:** the zip contains Bibiliya Yera text read aloud (© Bible Society of Rwanda). Upload it only as a
**private** Kaggle/Colab dataset. `data/training/` is in `.gitignore`; never commit or publish it.

## 3. Train (free GPU)

Follow the steps at the top of `notebooks/finetune_kaggle.ipynb` (Kaggle, GPU T4, Run all). It:

1. scores the current model on your test clips,
2. fine-tunes NVIDIA `stt_rw_conformer_ctc_large` (keeps its tokenizer; freezes the lower 6 of 18 layers),
3. scores again (word error rate and **verse references found correctly**),
4. exports `model.onnx` + `model.int8.onnx` for the app.

Script equivalent: `python tools/finetune_nemo.py --data umurongo-train.zip --out out`.

## 4. Check on the laptop, then switch

```
python tools/eval_asr.py data/training/umurongo-train.zip models/rw-conformer-ctc models/rw-conformer-ctc-new
```

Only switch if *verse refs right* goes up and WER does not get worse. Keep the old folder as a backup.

## Tips

- Small data + many epochs can make the model forget ordinary speech. If general transcripts get worse, lower
  `EPOCHS`, or add general Kinyarwanda speech with `--general-manifest` (e.g. a few thousand Common Voice
  Kinyarwanda clips, CC0, from Mozilla Data Collective).
- Training again later: add new clips, rebuild the zip, and set `INIT` to your previous `finetuned.nemo`.
