"""Make reading prompts for recording ASR training data.

Each prompt is a Bible reference said the way preachers say it
("Yohana gatatu kabiri", "Yohana igice cya gatatu umurongo wa kabiri",
"Abakorinto ya mbere cumi na gatatu kane" ...), plus common church phrases
and, optionally, verse text to read aloud.

    python tools/make_training_prompts.py data/bibles/bibiliya-yera.db -n 600 -o data/training/prompts.tsv
    python tools/make_training_prompts.py data/bibles/bibiliya-yera.db -n 600 --verses 200 -o ...

The Bible DB only supplies chapter/verse counts (and verse text with
--verses). Bibiliya Yera text is copyrighted: keep the prompts file and the
recordings local; never commit or publish them.

Output columns: id, prompt (what the reader sees), transcript (what the
model must learn to write), ref (expected reference, empty for phrases).
Every reference prompt is checked with the app's own parser, so a prompt
that the parser can't read is never written.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from umurongo.training import make_prompts, write_prompts  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bible_db")
    ap.add_argument("-n", type=int, default=500, help="reference prompts")
    ap.add_argument("--phrases", type=int, default=1, help="times to include each church phrase")
    ap.add_argument("--verses", type=int, default=0, help="also add N verses to read aloud (local use only)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("-o", "--out", default="data/training/prompts.tsv")
    a = ap.parse_args()
    rows, rejected = make_prompts(a.bible_db, a.n, a.phrases, a.verses, a.seed)
    out = write_prompts(rows, a.out)
    print(f"wrote {len(rows)} prompts to {out}")
    if rejected:
        print(f"{len(rejected)} generated phrasings were not understood by the parser, e.g.:")
        for t, want, got in rejected[:10]:
            print(f"  {t!r}: want {want}, parser gave {got or 'nothing'}")


if __name__ == "__main__":
    main()
