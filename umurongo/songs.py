"""Song lyrics kept as plain text files in data/songs/.

File format (UTF-8 .txt): the first line is the title; verses/choruses are
separated by an empty line. Lines starting with '#' are notes and are ignored.

    Amazing Grace
    # Indirimbo zo Gushimisha Imana 1
    Ubuntu bw'Imana butangaje
    ...

    (next verse)
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def parse_song(text: str, name: str = "") -> dict:
    lines = [l.rstrip() for l in text.replace("\r\n", "\n").split("\n")]
    lines = [l for l in lines if not l.lstrip().startswith("#")]
    while lines and not lines[0].strip():
        lines.pop(0)
    title = lines.pop(0).strip() if lines else (name or "Song")
    parts, cur = [], []
    for l in lines:
        if l.strip():
            cur.append(l.strip())
        elif cur:
            parts.append("\n".join(cur))
            cur = []
    if cur:
        parts.append("\n".join(cur))
    return {"name": name, "title": title, "parts": parts}


def safe_name(title: str) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "-", _norm(title)).strip("-")[:60] or "song"
    return base + ".txt"


class SongBook:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def all(self) -> list[dict]:
        out = []
        for f in sorted(self.folder.glob("*.txt")):
            try:
                out.append(parse_song(f.read_text(encoding="utf-8-sig"), f.name))
            except Exception:
                continue
        return sorted(out, key=lambda s: _norm(s["title"]))

    def get(self, name: str) -> dict | None:
        f = self.folder / Path(name).name
        if f.suffix != ".txt" or not f.is_file():
            return None
        return parse_song(f.read_text(encoding="utf-8-sig"), f.name)

    def search(self, q: str, limit: int = 50) -> list[dict]:
        songs = self.all()
        qn = _norm(q or "")
        if not qn:
            return songs[:limit]
        title_hits = [s for s in songs if qn in _norm(s["title"])]
        text_hits = [s for s in songs if s not in title_hits and qn in _norm(" ".join(s["parts"]))]
        return (title_hits + text_hits)[:limit]

    def save(self, title: str, lyrics: str, name: str | None = None) -> dict:
        title = title.strip() or "Song"
        fname = Path(name).name if name else safe_name(title)
        f = self.folder / fname
        if not name:
            i = 2
            while f.exists():
                f = self.folder / f"{Path(fname).stem}-{i}.txt"
                i += 1
        f.write_text(title + "\n\n" + lyrics.strip() + "\n", encoding="utf-8")
        return parse_song(f.read_text(encoding="utf-8"), f.name)

    def delete(self, name: str) -> bool:
        f = self.folder / Path(name).name
        if f.suffix == ".txt" and f.is_file():
            f.unlink()
            return True
        return False
