"""Build a Bible CSV from a folder of one-PDF-per-chapter files plus a
chapter_manifest.csv (sequence,book,chapter,...,file), as in
"Bibiliya_Yera_by_chapter". Books must be listed in canonical order (66).

    python tools/import_pdf_chapters.py Bibiliya_Yera_by_chapter out.csv
    python -m umurongo import out.csv --name "Bibiliya Yera" --primary

Uses `pdftotext` (poppler) when available, otherwise the pypdf package.
"""
import csv
import re
import shutil
import subprocess
import sys
from pathlib import Path

VERSE = re.compile(r"^(\d{1,3})\.\s*([^\d\s].*|)$")
HEADER = re.compile(r"^(.+?)\s+(\d{1,3})$")
END_PUNCT = tuple('.!?;:”"’»)')


def pdf_pages(path: Path) -> list[str]:
    if shutil.which("pdftotext"):
        txt = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True,
                             encoding="utf-8").stdout
        return txt.split("\f")
    from pypdf import PdfReader
    return [p.extract_text() or "" for p in PdfReader(str(path)).pages]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("’", "").replace("'", ""))


def parse_stream(lines: list[str], order: list[tuple[str, int, int]]):
    """Walk the whole Bible text in order. `order` = [(book_name, book_num, chapter)].
    A chapter starts at its "<Book> <chapter>" header line; verses are "N.text"
    lines numbered 1, 2, 3 ...; other lines continue the verse, except section
    headings, which sit between the end of one verse and the start of the next."""
    out: list[tuple[int, int, int, str]] = []
    idx = -1           # index into `order` of the current chapter
    verses: dict[int, list[str]] = {}
    cur = 0
    missing = []
    dropped: list[str] = []
    orphan = False

    def flush():
        if idx >= 0:
            _, bnum, ch = order[idx]
            if not verses:
                missing.append(f"{order[idx][0]} {ch}")
            for n, parts in verses.items():
                t = re.sub(r"“\s+", "“", " ".join(parts))
                out.append((bnum, ch, n, re.sub(r"\s+", " ", t).strip()))

    j = -1
    while j + 1 < len(lines):
        j += 1
        ln = lines[j]
        # header glued to the end of a line: "... yaremye. Kuva 33 Ihema"
        if idx + 1 < len(order) and not HEADER.match(ln):
            nb, _, nch = order[idx + 1]
            g = re.search(rf"\s({re.escape(nb)})\s+{nch}(\s+.*)?$", ln, flags=re.I)
            nxt = lines[j + 1] if j + 1 < len(lines) else ""
            if g and VERSE.match(nxt):
                head, tail = ln[:g.start()].strip(), (g.group(2) or "").strip()
                lines[j:j + 1] = [x for x in (head, f"{nb} {nch}", tail) if x]
                ln = lines[j]
        m = HEADER.match(ln)
        if m:
            hit = None
            for ahead in (1, 2, 3):  # a header can be missing in the source
                if idx + ahead < len(order):
                    nb, _, nch = order[idx + ahead]
                    if norm(m.group(1)) == norm(nb) and int(m.group(2)) == nch:
                        hit = ahead
                        break
            if hit:
                flush()
                for skip in range(1, hit):
                    missing.append(f"{order[idx + skip][0]} {order[idx + skip][2]}")
                idx += hit
                verses, cur, orphan = {}, 0, False
                continue
        if idx < 0:
            continue
        v1 = VERSE.match(ln)
        if v1 and int(v1.group(1)) == 1 and cur >= 5 and idx + 1 < len(order):
            # verse 1 again without a chapter header: the next chapter started
            flush()
            idx += 1
            verses, cur, orphan = {}, 0, False
        if ln.isdigit() or (ln.isupper() and len(ln) < 40 and not VERSE.match(ln)):
            continue  # page numbers, book title pages
        v = VERSE.match(ln)
        # next verse; tolerate a missing number (source typo) or a chapter
        # whose first verses are missing from the source
        if v and (cur < int(v.group(1)) <= cur + 3 or (cur == 0 and int(v.group(1)) > 0)):
            cur = int(v.group(1))
            verses[cur] = [v.group(2)]
            orphan = False
            continue
        if v and cur:
            # a numbered verse that does not fit here (pages missing from the
            # source): drop it and its lines rather than glue them onto `cur`
            orphan = True
            dropped.append(f"{order[idx][0]} {order[idx][2]}: {ln[:40]}")
            continue
        if orphan:
            continue
        # verse number glued inside a line, e.g. "... arabyeza -2.kuri uwo munsi"
        mid = re.search(rf"(?<![\d.]){cur + 1}\.(?=[^\d\s])", ln) if cur else None
        if mid:
            verses[cur].append(ln[:mid.start()].rstrip(" -"))
            cur += 1
            verses[cur] = [ln[mid.end():]]
            continue
        if cur == 0:
            continue  # heading before verse 1
        nxt = lines[j + 1] if j + 1 < len(lines) else ""
        nv = VERSE.match(nxt)
        prev = " ".join(verses[cur]).rstrip()
        is_heading = (bool(nv) and int(nv.group(1)) == cur + 1 and prev.endswith(END_PUNCT)
                      and not ln.endswith((".", "!", "?", ";", ",", "”", ":")))
        if not is_heading:
            verses[cur].append(ln)
    flush()
    if dropped:
        missing.append(f"{len(dropped)} out-of-place verse lines skipped, e.g. " + "; ".join(dropped[:3]))
    return out, missing


def main(folder: str, out_csv: str) -> None:
    folder_p = Path(folder)
    rows = list(csv.DictReader(open(folder_p / "chapter_manifest.csv", encoding="utf-8-sig")))
    books: list[str] = []
    for r in rows:
        if r["book"] not in books:
            books.append(r["book"])
    if len(books) != 66:
        sys.exit(f"expected 66 books, found {len(books)}")
    pages: dict[int, str] = {}   # source page number -> text (files share some pages)
    for r in rows:
        start = int(r["source_start_page"])
        for k, txt in enumerate(pdf_pages(folder_p / r["file"])):
            if txt.strip():
                pages.setdefault(start + k, txt)
    lines = [ln.strip() for p in sorted(pages) for ln in pages[p].splitlines() if ln.strip()]
    order = [(r["book"], books.index(r["book"]) + 1, int(r["chapter"])) for r in rows]
    verses, missing = parse_stream(lines, order)
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["book", "chapter", "verse", "text"])
        w.writerows(verses)
    print(f"{len(verses)} verses written to {out_csv}")
    for m in missing:
        print("WARNING no verses found for", m)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
