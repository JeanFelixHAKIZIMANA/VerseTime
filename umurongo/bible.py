"""Local Bible database (SQLite) and importers for common Bible file formats."""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .books import BOOKS, BY_OSIS, BY_USFM, by_num, lookup_id

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS verses (
    book INTEGER NOT NULL, chapter INTEGER NOT NULL, verse INTEGER NOT NULL,
    text TEXT NOT NULL, PRIMARY KEY (book, chapter, verse));
"""


@dataclass
class Verse:
    book: int
    chapter: int
    verse: int
    text: str

    @property
    def osis(self) -> str:
        return by_num(self.book).osis

    def label(self) -> str:
        return f"{by_num(self.book).kin} {self.chapter}:{self.verse}"


class Bible:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.name = self.meta("name") or self.path.stem

    # --- metadata --------------------------------------------------------
    def meta(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
        self.db.commit()

    # --- reading ---------------------------------------------------------
    def get(self, osis: str, chapter: int, verse: int) -> Verse | None:
        b = BY_OSIS[osis].num
        row = self.db.execute(
            "SELECT text FROM verses WHERE book=? AND chapter=? AND verse=?", (b, chapter, verse)
        ).fetchone()
        return Verse(b, chapter, verse, row[0]) if row else None

    def get_range(self, osis: str, chapter: int, v1: int, v2: int) -> list[Verse]:
        b = BY_OSIS[osis].num
        rows = self.db.execute(
            "SELECT verse, text FROM verses WHERE book=? AND chapter=? AND verse BETWEEN ? AND ? ORDER BY verse",
            (b, chapter, v1, v2),
        ).fetchall()
        return [Verse(b, chapter, v, t) for v, t in rows]

    def chapter_len(self, osis: str, chapter: int) -> int:
        b = BY_OSIS[osis].num
        row = self.db.execute("SELECT MAX(verse) FROM verses WHERE book=? AND chapter=?", (b, chapter)).fetchone()
        return row[0] or 0

    def neighbour(self, osis: str, chapter: int, verse: int, step: int) -> Verse | None:
        """Next/previous verse, crossing chapter boundaries."""
        b = BY_OSIS[osis].num
        if step > 0:
            row = self.db.execute(
                "SELECT book, chapter, verse, text FROM verses WHERE (book, chapter, verse) > (?,?,?) "
                "ORDER BY book, chapter, verse LIMIT 1", (b, chapter, verse)).fetchone()
        else:
            row = self.db.execute(
                "SELECT book, chapter, verse, text FROM verses WHERE (book, chapter, verse) < (?,?,?) "
                "ORDER BY book DESC, chapter DESC, verse DESC LIMIT 1", (b, chapter, verse)).fetchone()
        return Verse(*row) if row else None

    def all_verses(self) -> list[Verse]:
        rows = self.db.execute("SELECT book, chapter, verse, text FROM verses ORDER BY book, chapter, verse")
        return [Verse(*r) for r in rows]

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM verses").fetchone()[0]

    # --- writing ---------------------------------------------------------
    def add_many(self, rows: list[tuple[int, int, int, str]]) -> None:
        self.db.executemany("INSERT OR REPLACE INTO verses VALUES (?,?,?,?)", rows)
        self.db.commit()


# ---------------------------------------------------------------------------
# Importers. Each returns a list of (book_num, chapter, verse, text).
# ---------------------------------------------------------------------------

def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text)          # html-ish tags (MyBible, OpenLP)
    return re.sub(r"\s+", " ", text).strip()


def _book_num(value) -> int | None:
    if isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()):
        n = int(value)
        return n if 1 <= n <= 66 else None
    b = lookup_id(str(value))
    return b.num if b else None


def import_usfm(path: Path) -> list[tuple]:
    files = sorted(path.glob("*.*sfm")) + sorted(path.glob("*.SFM")) if path.is_dir() else [path]
    rows = []
    for f in files:
        txt = f.read_text(encoding="utf-8-sig", errors="replace")
        m = re.search(r"\\id\s+(\w{3})", txt)
        if not m or m.group(1).upper() not in BY_USFM:
            continue
        book = BY_USFM[m.group(1).upper()].num
        # drop footnotes / cross refs / figures, keep word text of \w word|attr\w*
        txt = re.sub(r"\\(f|fe|x|fig)\s.*?\\\1\*", " ", txt, flags=re.S)
        txt = re.sub(r"\\\+?w\s+([^|\\]*)(\|[^\\]*)?\\\+?w\*", r"\1", txt)
        chapter = 0
        verse = None
        buf: list[str] = []

        def flush():
            if chapter and verse is not None:
                t = re.sub(r"\\[a-z0-9+]+\*?", " ", " ".join(buf))
                t = _clean(t)
                if t:
                    rows.append((book, chapter, verse, t))

        for tok in re.split(r"(\\c\s+\d+|\\v\s+\d+[-\d]*)", txt):
            if tok.startswith("\\c"):
                flush(); verse = None; buf = []
                chapter = int(tok.split()[1])
            elif tok.startswith("\\v"):
                flush(); buf = []
                verse = int(re.match(r"\d+", tok.split()[1]).group())
            else:
                buf.append(tok)
        flush()
    return rows


def import_osis(path: Path) -> list[tuple]:
    """OSIS XML, both container (<verse osisID>text</verse>) and milestone (sID/eID) styles."""
    rows: dict[tuple, list[str]] = {}
    state: dict = {"cur": None}
    skip = {"note", "title", "reference"}

    def key_of(oid: str):
        parts = oid.split(" ")[0].split(".")
        if len(parts) >= 3 and parts[0] in BY_OSIS and parts[1].isdigit() and parts[2].isdigit():
            return (BY_OSIS[parts[0]].num, int(parts[1]), int(parts[2]))
        return None

    def walk(el):
        tag = el.tag.split("}")[-1]
        if tag in skip:
            return
        if tag == "verse":
            if el.get("eID"):
                state["cur"] = None
            else:
                k = key_of(el.get("osisID") or el.get("sID") or "")
                if k:
                    rows.setdefault(k, [])
                    state["cur"] = k
        if el.text and state["cur"]:
            rows[state["cur"]].append(el.text)
        for child in el:
            walk(child)
            if child.tail and state["cur"]:
                rows[state["cur"]].append(child.tail)
        if tag == "verse" and not el.get("sID") and not el.get("eID"):
            state["cur"] = None  # container verse ends here

    walk(ET.parse(path).getroot())
    out = []
    for (b, c, v), parts in rows.items():
        t = _clean(" ".join(parts))
        if t:
            out.append((b, c, v, t))
    return out


def import_zefania(path: Path) -> list[tuple]:
    rows = []
    root = ET.parse(path).getroot()
    for bk in root.iter("BIBLEBOOK"):
        b = _book_num(bk.get("bnumber") or bk.get("bname", ""))
        if not b:
            continue
        for ch in bk.iter("CHAPTER"):
            for v in ch.iter("VERS"):
                t = _clean("".join(v.itertext()))
                if t:
                    rows.append((b, int(ch.get("cnumber")), int(v.get("vnumber")), t))
    return rows


def import_openlp(path: Path) -> list[tuple]:
    db = sqlite3.connect(str(path))
    books = {bid: ref for bid, ref in db.execute("SELECT id, book_reference_id FROM book")}
    rows = []
    for bid, ch, v, t in db.execute("SELECT book_id, chapter, verse, text FROM verse"):
        ref = books.get(bid)
        if ref and 1 <= ref <= 66:
            rows.append((ref, ch, v, _clean(t)))
    return rows


_MYBIBLE = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160, 190, 220, 230, 240,
            250, 260, 290, 300, 310, 330, 340, 350, 360, 370, 380, 390, 400, 410, 420, 430, 440, 450, 460,
            470, 480, 490, 500, 510, 520, 530, 540, 550, 560, 570, 580, 590, 600, 610, 620, 630, 640, 650,
            660, 670, 680, 690, 700, 710, 720, 730]
_MYBIBLE_MAP = {code: i + 1 for i, code in enumerate(_MYBIBLE)}


def import_mybible(path: Path) -> list[tuple]:
    db = sqlite3.connect(str(path))
    rows = []
    for bn, ch, v, t in db.execute("SELECT book_number, chapter, verse, text FROM verses"):
        b = _MYBIBLE_MAP.get(bn)
        if b:
            rows.append((b, ch, v, _clean(t)))
    return rows


def import_csv(path: Path) -> list[tuple]:
    text = path.read_text(encoding="utf-8-sig")
    dialect = csv.Sniffer().sniff(text[:4096], delimiters=",\t;|")
    reader = csv.reader(text.splitlines(), dialect)
    rows = []
    for r in reader:
        if len(r) < 4:
            continue
        b = _book_num(r[0])
        if not b or not r[1].strip().isdigit() or not r[2].strip().isdigit():
            continue  # header or bad line
        rows.append((b, int(r[1]), int(r[2]), _clean(",".join(r[3:]) if dialect.delimiter == "," else r[3])))
    return rows


def import_json(path: Path) -> list[tuple]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = []
    if isinstance(data, dict) and "verses" in data:
        data = data["verses"]
    if isinstance(data, list):  # [{book, chapter, verse, text}]
        for d in data:
            b = _book_num(d.get("book") or d.get("book_id") or d.get("book_name"))
            if b:
                rows.append((b, int(d["chapter"]), int(d["verse"]), _clean(d["text"])))
    elif isinstance(data, dict):  # {book: {chapter: {verse: text}}}
        for bk, chapters in data.items():
            b = _book_num(bk)
            if not b:
                continue
            for ch, verses in chapters.items():
                for v, t in verses.items():
                    rows.append((b, int(ch), int(v), _clean(t)))
    return rows


IMPORTERS = {
    "usfm": import_usfm, "osis": import_osis, "zefania": import_zefania,
    "openlp": import_openlp, "mybible": import_mybible, "csv": import_csv, "json": import_json,
}


def guess_format(path: Path) -> str:
    if path.is_dir():
        return "usfm"
    suf = path.suffix.lower()
    if suf in (".usfm", ".sfm"):
        return "usfm"
    if suf in (".csv", ".tsv", ".txt"):
        return "csv"
    if suf == ".json":
        return "json"
    if suf == ".xml":
        head = path.read_text(encoding="utf-8", errors="ignore")[:3000]
        return "zefania" if "XMLBIBLE" in head.upper() else "osis"
    if suf in (".sqlite", ".sqlite3", ".db"):
        db = sqlite3.connect(str(path))
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return "mybible" if "verses" in tables and "book" not in tables else "openlp"
    raise ValueError(f"Cannot guess format of {path}; pass --format")


def import_bible(src: str | Path, dest: str | Path, name: str, fmt: str | None = None,
                 license_note: str = "") -> Bible:
    src = Path(src)
    fmt = fmt or guess_format(src)
    rows = IMPORTERS[fmt](src)
    if not rows:
        raise ValueError(f"No verses found in {src} (format {fmt})")
    dest = Path(dest)
    if dest.exists():
        dest.unlink()
    bible = Bible(dest)
    bible.add_many(rows)
    bible.set_meta("name", name)
    bible.set_meta("source", src.name)
    if license_note:
        bible.set_meta("license", license_note)
    bible.name = name
    return bible
