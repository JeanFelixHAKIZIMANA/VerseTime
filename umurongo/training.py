"""Training data for the offline Kinyarwanda speech model.

Reading prompts (Bible references said the way preachers say them, church
phrases, optionally verse text) and the clips people record for them at
/record. See tools/make_training_prompts.py and TRAINING.md.

Bibiliya Yera text is copyrighted: prompts with verse text and the
recordings stay on this computer; never commit or publish them.
"""
from __future__ import annotations

import random
import sqlite3
from pathlib import Path

from .books import BOOKS, BY_OSIS
from .refparser import find_references
from .textutil import asr_transcript, number_words

# How a numbered book is said: {n} is mbere / kabiri / gatatu.
NUMBERED_SPOKEN = {
    "Sam": ["Samweli wa {n}", "Samweli ya {n}", "icya {n} cya Samweli"],
    "Kgs": ["Abami ba {n}", "Abami ya {n}", "icya {n} cy'Abami"],
    "Chr": ["Ngoma ya {n}", "icya {n} cy'Ngoma"],
    "Cor": ["Abakorinto ya {n}", "Abakorinto ba {n}", "icya {n} cy'Abakorinto"],
    "Thess": ["Abatesalonike ya {n}", "Abatesalonike ba {n}"],
    "Tim": ["Timoteyo wa {n}", "Timoteyo ya {n}", "icya {n} cya Timoteyo"],
    "Pet": ["Petero wa {n}", "Petero ya {n}", "icya {n} cya Petero"],
    "John": ["Yohana wa {n}", "Yohana ya {n}", "icya {n} cya Yohana"],
}
ORD = {1: "mbere", 2: "kabiri", 3: "gatatu"}

# Books preachers quote most get more prompts.
POPULAR = {"Gen": 4, "Exod": 2, "Ps": 6, "Prov": 4, "Isa": 4, "Jer": 2, "Matt": 6, "Mark": 4, "Luke": 5,
           "John": 8, "Acts": 5, "Rom": 6, "1Cor": 4, "2Cor": 3, "Gal": 3, "Eph": 4, "Phil": 4, "Heb": 4,
           "Jas": 3, "1Pet": 3, "1John": 3, "Rev": 4}

# Reference templates. {b} book, {c} chapter words, {v} verse, {v2} end verse.
TEMPLATES = [
    (6, "{b} {c} {v}"),
    (4, "{b} igice cya {c} umurongo wa {v}"),
    (3, "{b} {c} umurongo wa {v}"),
    (2, "dusome muri {b} igice cya {c} umurongo wa {v}"),
    (2, "turasoma {b} {c} {v}"),
    (2, "{b} {c} {v} kugeza ku {v2}"),
    (2, "{b} igice cya {c} umurongo wa {v} kugeza ku wa {v2}"),
    (1, "{b} {c} ku murongo wa {v}"),
    (1, "mu gitabo cya {b} igice cya {c} umurongo wa {v}"),
    (1, "{b} igice cya {c} imirongo kuva ku wa {v} kugeza ku wa {v2}"),
    (1, "{b} {c} {v} n'uwa {v1}"),
    (1, "{b} igice cya {c}"),
    (1, "reka dusome {b} igice cya {c}"),
]

# Short things said in church that the model should also get right.
PHRASES = [
    "amen", "haleluya", "imana ishimwe", "yesu ashimwe", "mwese muhagarare", "nimwicare",
    "dusenge", "reka dusenge", "turakomeza dusome", "umurongo ukurikira", "dusubire inyuma",
    "ijambo ry'imana", "mu izina rya yesu", "bavandimwe", "mwakoze cyane", "imana ibahe umugisha",
    "tubyumve neza", "nimwumve neza", "tuzasoma", "dukomeze", "umurongo wa nyuma",
]


def chapter_verse_counts(db: Path) -> dict[str, dict[int, int]]:
    con = sqlite3.connect(db)
    out: dict[str, dict[int, int]] = {}
    for book, ch, mx in con.execute("SELECT book, chapter, MAX(verse) FROM verses GROUP BY book, chapter"):
        out.setdefault(BOOKS[book - 1].osis, {})[ch] = mx
    return out


def spoken_book(osis: str, rnd: random.Random) -> str:
    b = BY_OSIS[osis]
    if osis[0].isdigit():
        return rnd.choice(NUMBERED_SPOKEN[osis[1:]]).format(n=ORD[int(osis[0])])
    return b.kin


def num(n: int, rnd: random.Random) -> str:
    return number_words(n, rnd.choice(["na", "na", "n"]))


def num_after_linker(n: int, rnd: random.Random) -> str:
    """After 'igice cya' / 'umurongo wa' 1 is 'mbere' and 10 is 'cumi'."""
    return "mbere" if n == 1 else "cumi" if n == 10 else num(n, rnd)


def make_ref_prompt(counts, rnd: random.Random):
    books = [o for o in counts if o in BY_OSIS]
    osis = rnd.choices(books, weights=[POPULAR.get(o, 1) for o in books])[0]
    ch = rnd.choice(list(counts[osis]))
    nv = counts[osis][ch]
    v = rnd.randint(1, nv)
    weight, tpl = rnd.choices(TEMPLATES, weights=[w for w, _ in TEMPLATES])[0]
    if "{v2}" in tpl and v >= nv:
        tpl = "{b} {c} {v}"
    if "{v1}" in tpl and v >= nv:
        tpl = "{b} {c} {v}"
    v2 = rnd.randint(v + 1, min(nv, v + 12)) if v < nv else v
    # a numbered book said with a bare chapter only is ambiguous ("Yohana ya kabiri")
    if osis in ("2John", "3John") and "{v}" not in tpl:
        tpl = "{b} {c} {v}"
    b = spoken_book(osis, rnd)
    linked = "igice cya {c}" in tpl
    text = tpl.format(
        b=b, c=num_after_linker(ch, rnd) if linked else num(ch, rnd),
        v=num_after_linker(v, rnd) if "wa {v}" in tpl else num(v, rnd),
        v1=num(v + 1, rnd) if v < nv else "", v2=num_after_linker(v2, rnd) if "wa {v2}" in tpl else num(v2, rnd))
    if "{v}" not in tpl:
        ref = f"{osis} {ch}"
    elif "{v2}" in tpl:
        ref = f"{osis} {ch}:{v}-{v2}"
    elif "{v1}" in tpl:
        ref = f"{osis} {ch}:{v}-{v + 1}"
    else:
        ref = f"{osis} {ch}:{v}"
    return text, ref


def parsed(text: str) -> str:
    refs, _ = find_references(text)
    if len(refs) != 1:
        return ""
    r = refs[0]
    s = f"{r.osis} {r.chapter}"
    if r.verse:
        s += f":{r.verse}"
        if r.verse_end and r.verse_end != r.verse:
            s += f"-{r.verse_end}"
    return s



def make_prompts(bible_db: str | Path, n: int = 500, phrases: int = 1, verses: int = 0, seed: int = 7):
    """Return (rows, rejected). rows = [(prompt_text, ref)]; every reference
    prompt is checked with the app's own parser."""
    rnd = random.Random(seed)
    counts = chapter_verse_counts(Path(bible_db))
    rows, seen, rejected = [], set(), []
    tries = 0
    while len(rows) < n and tries < n * 20:
        tries += 1
        text, ref = make_ref_prompt(counts, rnd)
        if text in seen:
            continue
        seen.add(text)
        got = parsed(text)
        if got != ref:
            rejected.append((text, ref, got))
            continue
        rows.append((text, ref))
    rows += [(p, "") for p in PHRASES for _ in range(phrases)]
    if verses:
        con = sqlite3.connect(str(bible_db))
        for _b, _c, _v, t in con.execute(
                "SELECT book, chapter, verse, text FROM verses ORDER BY RANDOM() LIMIT ?", (verses,)):
            if 3 <= len(t.split()) <= 40:   # long verses make clips past 20 s
                rows.append((t, ""))
    rnd.shuffle(rows)
    return rows, rejected


def write_prompts(rows, out: str | Path) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write("id\tprompt\ttranscript\tref\n")
        for i, (text, ref) in enumerate(rows, 1):
            text = " ".join(text.split())
            f.write(f"{i:05d}\t{text[0].upper() + text[1:]}\t{asr_transcript(text)}\t{ref}\n")
    return out


def read_prompts(path: str | Path) -> list[dict]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    keys = lines[0].split("\t")
    return [dict(zip(keys, ln.split("\t"))) for ln in lines[1:] if ln.strip()]
