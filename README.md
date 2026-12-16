# Umurongo

Offline Kinyarwanda sermon verse finder. It listens to the preacher, turns the
speech into text on the laptop itself, spots Bible references and quoted
verses, looks them up in a local Kinyarwanda Bible, and shows them full screen
on the projector. No internet is needed during the service. An optional
online helper catches looser paraphrases when a connection is available.

```
microphone ─▶ speech-to-text (offline) ─▶ verse detector ─▶ local Bible DB ─▶ projector page
                                              ▲
                     optional online helper ──┘ (book/chapter/verse numbers only)
```

## What it detects

| The preacher says | Shown |
|---|---|
| "Yohana 3:16", "Yohana 3 16" | Yohana 3:16 |
| "Yohana igice cya gatatu umurongo wa cumi na gatandatu" | Yohana 3:16 |
| "Abakorinto ya mbere igice cya cumi na gatatu umurongo wa kane" | 1 Abakorinto 13:4 |
| "Icya kabiri cy'Abami igice cya gatanu" | 2 Abami 5 |
| "Zaburi ya makumyabiri n'eshatu" | Zaburi 23 |
| "Abaroma igice cya munani, ku murongo wa 28 kugeza ku wa 30" | Abaroma 8:28-30 |
| "mu gitabo cya Yesaya …" (later) "… igice cya 53 umurongo wa 5" | Yesaya 53:5 |
| "… umurongo wa karindwi" (after a reference) | next verse in the same chapter |
| Reads a verse aloud without naming it | the matching verse (fuzzy match against the whole Bible) |

Kinyarwanda number words are understood (1 to 199, every noun-class form), as
are Protestant (Bibiliya Yera) and Catholic (Bibiliya Ntagatifu) book names and
common speech-recognition misspellings. When the preacher keeps reading, the
screen follows to the next verse by itself.

## Quick start (Windows)

1. Install Python 3.10+ from python.org (tick "Add to PATH").
2. Double-click `install.bat` (needs internet once).
3. Import a Bible (see below). To try the app straight away with the
   public-domain English WEB Bible: `.venv\Scripts\python tools\make_demo_bible.py`
4. Add a speech model (see below), or skip it and type text to test.
5. Double-click `start.bat`. The operator screen opens in the browser. Click
   **Open projector screen**, drag that window to the projector and press **F**.

Linux/macOS: `./install.sh`, then `./start.sh`.

### One-click start on Sunday

`install.bat` puts an **Umurongo** icon on the Desktop (or run
`create_shortcut.bat`). It starts the app with offline speech, opens the
projector screen full screen on the second display (Edge or Chrome). It does
not start listening: press **🎙 Tangira kumva** when the service starts, or tick
**Start listening when the app opens** in Settings. Same as
`start.bat --projector --offline` (add `--listen` to start listening at once).

### Sermon plan

Tab **Sermon plan**: paste the preacher's notes or open a `.txt`/`.docx`. Every
verse reference in it (e.g. `Yohana 3:16-18; Zaburi 23`) becomes a one-tap
button, and while listening these passages are checked first (a read verse
matching ≥80% is shown at once). The whole Bible is still searched as before.
Saved in `data/sermon_plan.txt`.

### Songs

Tab **Songs**: **+ New**, paste the words with one empty line between verses and
chorus. Tap a song to show verse 1; `→`/`←` move through the verses. Songs are
plain text files in `data/songs/` (first line = title). While a song is on the
screen, only a clearly spoken reference ("Yohana 3:16") replaces it.

### Sermon summary (needs internet)

Button **📝 Incamake** after the sermon: Claude reads the transcript and writes,
in Kinyarwanda, the main topic, what to remember and one practice to start this
week, plus the list of verses read. Ready to copy into WhatsApp; also saved in
`data/sermons/`. Needs `ant auth login` once on this PC (or a Claude API key
in Settings). Without internet you still get the verse list.

### Operator keys

`Enter` show the newest detected verse · `←` `→` previous/next verse ·
`B` blank the screen · `/` search (type "Yohana 3:16" or words from a verse).

Auto-show modes: **Spoken references** (default: references like "Yohana 3:16"
go straight to the screen, quoted verses wait for a click), **Everything
confident**, or **Off** (operator approves every verse).

Projector on another computer: set `"host": "0.0.0.0"` in `data/config.json`
and open `http://<laptop-ip>:8765/display` on the other machine (same Wi-Fi/LAN,
no internet needed).

## Getting a Kinyarwanda Bible (licensing)

The app does **not** ship Kinyarwanda Bible text. The main translations,
Bibiliya Yera (2001) and Bibiliya Ntagatifu (2012), are published by the Bible
Society of Rwanda ([YouVersion: BYSB](https://www.bible.com/versions/351-bysb-bibiliya-yera),
[YouVersion: Bibiliya Ntagatifu](https://www.bible.com/versions/430)), and I
found no openly licensed Kinyarwanda Bible on eBible.org's catalogue
([translations list](https://github.com/BibleNLP/ebible)). Using one in church
software needs permission from the publisher, so:

1. Ask the **Bible Society of Rwanda** for a digital file (USFM or OSIS) and
   written permission for projection in your church. Churches usually get this.
2. If your church already licenses a Kinyarwanda Bible in projection software
   (OpenLP, EasyWorship export, Zefania XML, MyBible), import that file.

```
python -m umurongo import path\to\bible.xml --name "Bibiliya Yera" --license "Permission from BSR, 2026"
python -m umurongo import path\to\english.xml --name "WEB" --secondary   # optional second translation
```

Supported formats: USFM folder/file, OSIS XML, Zefania XML, OpenLP SQLite,
MyBible SQLite, CSV (`book,chapter,verse,text`, book as USFM id, OSIS id,
number 1-66 or name) and JSON.

### Importing a Bible split into one PDF per chapter

If your Bible comes as many PDFs plus a `chapter_manifest.csv` (columns
`sequence, book, chapter, source_start_page, source_end_page, file`), turn it into
a CSV and import it:

```
python tools/import_pdf_chapters.py path\to\pdf_folder bible.csv
python -m umurongo import bible.csv --format csv --name "Bibiliya Yera" --out data/bibles/bibiliya-yera.db --primary
```

The script prints chapters that look incomplete (pages missing from the PDFs).

## Projector background

In the operator page, under **Settings → Background**:

- **Black screen**: the default.
- **One picture**: click a picture to use it.
- **Random pictures**: a new picture with each new scripture, or on a timer.

Click **+ Add picture** to upload your own photos (JPG, PNG, WEBP). They are kept in
`data/backgrounds/`; you can also copy pictures into that folder directly. Six
built-in backgrounds are included. **Darken picture** keeps the text readable.

## Online speech-to-text (quickest to set up)

If you don't want to install a speech model, Umurongo can send each sentence
of audio to an online Kinyarwanda speech service. Verse detection, the Bible
and the projector still run on the laptop. If the internet drops, the
transcript pauses and the operator can keep typing or searching.

**Sunbird AI (recommended).** Kinyarwanda is supported (`kin`) by their
[speech-to-text API](https://docs.sunbird.ai/api-reference/speech/speech-to-text.md)
([languages](https://docs.sunbird.ai/languages.md)). They list a free tier
with limited requests per hour ([API page](https://salt.sunbird.ai/API)).
Get an API key from your Sunbird dashboard (or ask info@sunbird.ai), then put
it in `data/config.json`:

```json
{ "asr": { "engine": "sunbird", "sunbird_token": "PASTE-YOUR-KEY" } }
```

**Google Cloud Speech-to-Text.** Kinyarwanda (`rw-RW`) is available in the
`eu` region with the `long` and `short` models
([language list](https://docs.cloud.google.com/speech-to-text/docs/languages)).
Needs a Google Cloud project with billing, `pip install google-cloud-speech`,
and `gcloud auth application-default login`, then:

```json
{ "asr": { "engine": "google", "google_project": "your-project-id" } }
```

Start the app, click **Tangira kumva** (start listening), and speak.

## Speech models (offline)

Put one model in `models/` and the app finds it. All are free; check each
licence.

| Model | Where it runs | Notes |
|---|---|---|
| NVIDIA Conformer-CTC Large, Kinyarwanda ([card](https://huggingface.co/nvidia/stt_rw_conformer_ctc_large)) | Any laptop CPU, fast | CC-BY-4.0, ~120M params. The Transducer sibling reports 16.2% test WER ([card](https://huggingface.co/nvidia/stt_rw_conformer_transducer_large)). Export once with `tools/export_nemo_kinyarwanda.py` (Colab is fine) → `models/rw-conformer-ctc`. **Recommended for a modest laptop.** |
| Whisper-small Kinyarwanda ([mbazaNLP](https://huggingface.co/mbazaNLP/Whisper-Small-Kinyarwanda)) | Laptop CPU | ~24 WER per its card; gated, licence listed only as "cc". Convert with `tools/convert_whisper.py` → `models/whisper-rw`. |
| Sunbird faster-whisper, 51 African languages ([card](https://huggingface.co/Sunbird/faster-whisper-51-african-languages)) | NVIDIA GPU (slow on CPU) | Apache-2.0, Whisper large-v3, most accurate option if you have a GPU. `tools/get_sunbird_model.py` → `models/whisper-rw`. |

Test a model on a recording: `python -m umurongo transcribe sermon.wav`.
Rehearse a whole service from a recording: `python -m umurongo run --wav sermon.wav`.
Microphones: `python -m umurongo devices`, then set `"asr": {"input_device": N}`.

A wired lapel/handheld mic or a feed from the church mixer works far better
than the laptop's built-in mic.

**Train the offline model on church speech** (spoken references such as
"Yohana gatatu kabiri", your preachers' voices, your microphone): record at
`/record`, then fine-tune on a free Kaggle GPU. See [TRAINING.md](TRAINING.md).

## Online helper (optional)

Tick **Online helper** in the operator screen. Every ~12 s it sends the last
few sentences of transcript to Claude (`claude-opus-5-5`) and asks which verses
are being quoted or paraphrased; only book/chapter/verse numbers come back and
the text is still read from the local Bible. Set up once with
`ant auth login` (or set `ANTHROPIC_API_KEY`). If the internet drops, it
silently stops and everything else keeps working.

## How detection works

* `umurongo/refparser.py`: rule-based parser for written and spoken references
  (book aliases, Kinyarwanda numbers, "igice/umurongo", ranges, context).
* `umurongo/quotes.py`: character 4-gram index over every verse plus RapidFuzz
  re-ranking; robust to recognition errors; ~3 ms per check on 31,000 verses.
* `umurongo/core.py`: merges both, avoids repeats, auto-follows reading.
* `umurongo/server.py` + `umurongo/web/`: local operator and projector pages.

Run the tests: `pip install pytest && python -m pytest`.

## Status

Detection, Bible import, operator and projector screens are tested
(`tests/`, 34 tests). Speech recognition accuracy in a real church (echo,
music, code-switching with English/French) has not been measured yet; try your
own recordings with `transcribe` and `run --wav` before a Sunday service.
