"""Find spoken or written Bible references in Kinyarwanda text.

Handles, for example:
    "Yohana 3:16", "Yohana 3 16", "1 Abakorinto 13:4-7"
    "Yohana igice cya gatatu umurongo wa cumi na gatandatu"
    "Abakorinto ya mbere igice cya cumi na gatatu"
    "Icya kabiri cy'Abami igice cya 5"
    "Zaburi ya makumyabiri n'eshatu"
    "... umurongo wa cumi na karindwi"   (uses the book/chapter in context)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

from .books import BOOKS, BY_OSIS, NUMBERED_BASES
from .textutil import UNITS, parse_number, tokenize

CHAPTER_WORDS = {"igice", "umutwe", "ibice", "igise", "gice", "nshya", "njyo", "igiye"}
VERSE_WORDS = {"umurongo", "imirongo", "murongo", "umulongo", "imilongo", "umunwa", "munwa", "imirwa",
               "umungo", "mungo", "umurogo", "umuringo", "umurongwa"}
LINKERS = {"cya", "ca", "cy", "wa", "ya", "ba", "iya", "y", "w", "rya", "bya", "ibya", "by"}
FILLERS = {"ku", "mu", "na", "n", "kuri", "uhereye", "guhera", "kandi", "noneho"}
RANGE_WORDS = {"-", "kugeza", "kugera", "kuzageza", "gushyika", "kugeze", "ugeza", "ugeze", "geza", "kugezaho"}
BOOK_INTRO = {"igitabo", "gitabo"}
ORDINAL_BOOK_NUM = {"mbere": 1, "1": 1, "kabiri": 2, "2": 2, "gatatu": 3, "3": 3}

MAX_CHAPTER = 150
MAX_VERSE = 176
ROMAN = {"ii": 2, "iii": 3, "iv": 4, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "xi": 11, "xii": 12}


@dataclass
class Reference:
    osis: str
    chapter: int
    verse: int | None = None
    verse_end: int | None = None
    start: int = 0           # token index where the reference begins
    end: int = 0             # token index after the reference
    confidence: float = 1.0
    source: str = "explicit"  # explicit | context

    @property
    def key(self) -> tuple:
        return (self.osis, self.chapter, self.verse, self.verse_end)

    def label(self) -> str:
        b = BY_OSIS[self.osis]
        s = f"{b.kin} {self.chapter}"
        if self.verse:
            s += f":{self.verse}"
            if self.verse_end and self.verse_end != self.verse:
                s += f"-{self.verse_end}"
        return s


@dataclass
class Context:
    """What the speaker is currently talking about (book/chapter/verse)."""
    osis: str | None = None
    chapter: int | None = None
    verse: int | None = None


# --- alias index -----------------------------------------------------------
# entry = ("book", osis) or ("base", base_name)
_INDEX: dict[tuple[str, ...], tuple[str, str]] = {}


def _add(name: str, entry: tuple[str, str]) -> None:
    toks = tuple(t for t in tokenize(name) if not t.isdigit())
    if toks and toks not in _INDEX:
        _INDEX[toks] = entry


for _base in NUMBERED_BASES:
    _add(_base, ("base", _base))
for _b in BOOKS:
    if _b.osis[0].isdigit():
        continue
    for _name in (_b.kin, *_b.aliases):
        _add(_name, ("book", _b.osis))

_MAX_ALIAS_LEN = max(len(k) for k in _INDEX)
# Single-token names long enough to fuzzy-match ASR misspellings.
_FUZZY_KEYS = {k[0]: v for k, v in _INDEX.items() if len(k) == 1 and len(k[0]) >= 5}
_FUZZY_LIST = list(_FUZZY_KEYS)


def _match_book(tokens: list[str], i: int) -> tuple[tuple[str, str], int, float] | None:
    for ln in range(min(_MAX_ALIAS_LEN, len(tokens) - i), 0, -1):
        key = tuple(tokens[i:i + ln])
        if key in _INDEX:
            return _INDEX[key], ln, 1.0
    t = tokens[i]
    if len(t) >= 5 and t.isalpha():
        hit = process.extractOne(t, _FUZZY_LIST, scorer=fuzz.ratio, score_cutoff=84)
        if hit:
            return _FUZZY_KEYS[hit[0]], 1, hit[1] / 100.0
    return None


def _num(tokens: list[str], i: int) -> tuple[int, int] | None:
    return parse_number(tokens, i, allow_ordinal_one=True)


def _parse_verse_phrase(tokens: list[str], j: int) -> tuple[int, int] | None:
    """'[ku] umurongo [wa] NUMBER' -> (verse, new_j)."""
    k = j
    skipped = 0
    while k < len(tokens) and tokens[k] in FILLERS and skipped < 2:
        k += 1
        skipped += 1
    if k < len(tokens) and tokens[k] in VERSE_WORDS:
        k += 1
        # "imirongo kuva ku wa 10 ...", "umurongo uhereye ku wa 10 ..."
        while k < len(tokens) and tokens[k] in {"kuva", "uhereye", "guhera", "ku", "kuri"}:
            k += 1
        if k < len(tokens) and tokens[k] in LINKERS | {"uwa", "kuwa"}:
            k += 1
        r = _num(tokens, k)
        if r:
            return r[0], k + r[1]
    return None


def _parse_range(tokens: list[str], j: int, verse: int) -> tuple[int, int] | None:
    k = j
    if k < len(tokens) and (tokens[k] in RANGE_WORDS or tokens[k].endswith(("geza", "geze"))):
        k += 1
        while k < len(tokens) and (tokens[k] in {"ku", "kuri", "wa", "ya", "kuwa", "uwa"} or tokens[k] in VERSE_WORDS):
            k += 1
        r = _num(tokens, k)
        if r and verse < r[0] <= MAX_VERSE:
            return r[0], k + r[1]
    elif k < len(tokens) and tokens[k] in {"na", "n"}:
        k2 = k + 2 if k + 1 < len(tokens) and tokens[k + 1] in {"uwa", "uwo", "wa", "uwe"} else k + 1
        r = _num(tokens, k2)
        if r and r[0] == verse + 1:
            return r[0], k2 + r[1]
    return None


TENS_START = {"cumi", "icumi", "makumyabiri", "makumyabili", "mirongo", "ijana"}
# Books usually cited by chapter alone, so a bare number after the name is a chapter.
BARE_CHAPTER_BOOKS = {"Ps"}


def _parse_chapter_verse(tokens: list[str], j: int, allow_linker: bool, bare_chapter_ok: bool = False):
    """Parse chapter (and optional verse/range) starting at j.

    Returns (chapter, verse, verse_end, new_j) or None.
    """
    n = len(tokens)
    chapter = None
    if j + 1 < n and tokens[j] in {"mu", "muri"} and tokens[j + 1] in CHAPTER_WORDS:
        j += 1                                  # "Yohana mu gice cya gatatu"
    if j < n and tokens[j].isdigit():
        chapter = int(tokens[j])
        j += 1
        if j + 1 < n and tokens[j] == ":" and tokens[j + 1].isdigit():
            verse = int(tokens[j + 1])
            j += 2
            rng = _parse_range(tokens, j, verse)
            if rng:
                return chapter, verse, rng[0], rng[1]
            return chapter, verse, None, j
        if j < n and tokens[j].isdigit():
            verse = int(tokens[j])
            j += 1
            rng = _parse_range(tokens, j, verse)
            if rng:
                return chapter, verse, rng[0], rng[1]
            return chapter, verse, None, j
    elif j < n and tokens[j] in CHAPTER_WORDS:
        k = j + 1
        if k < n and tokens[k] in LINKERS:
            k += 1
        r = _num(tokens, k)
        if not r:
            return None
        chapter, j = r[0], k + r[1]
    elif allow_linker and j + 1 < n and tokens[j] in LINKERS:
        r = _num(tokens, j + 1)
        if not r:
            return None
        chapter, j = r[0], j + 1 + r[1]
    else:
        # bare spoken numbers: "Abaheburayo karindwi makumyabiri na gatatu",
        # "Abefeso ii umurongo wa munani". Only accepted when a verse follows.
        r = (ROMAN[tokens[j]], 1) if j < n and tokens[j] in ROMAN else parse_number(tokens, j, False)
        if not r or not (1 <= r[0] <= MAX_CHAPTER):
            return None
        chapter, k = r[0], j + r[1]
        v = _parse_verse_phrase(tokens, k)
        if not v:
            r2 = parse_number(tokens, k, False)
            v = (r2[0], k + r2[1]) if r2 else None
        if not v and k + 1 < n and tokens[k] in {"na", "n"} and tokens[k + 1] in TENS_START:
            # "Abaroma umunani na makumyabiri n umunani" (8:28)
            r2 = parse_number(tokens, k + 1, False)
            v = (r2[0], k + 1 + r2[1]) if r2 else None
        if not v and bare_chapter_ok:
            return chapter, None, None, k         # "Zaburi makumyabiri n eshatu"
        if not v or not (1 <= v[0] <= MAX_VERSE):
            return None
        verse, j = v
        rng = _parse_range(tokens, j, verse)
        if rng:
            return chapter, verse, rng[0], rng[1]
        return chapter, verse, None, j

    if not (1 <= chapter <= MAX_CHAPTER):
        return None
    v = _parse_verse_phrase(tokens, j)
    if v and 1 <= v[0] <= MAX_VERSE:
        verse, j = v
        rng = _parse_range(tokens, j, verse)
        if rng:
            return chapter, verse, rng[0], rng[1]
        return chapter, verse, None, j
    return chapter, None, None, j


WEAK_VERSE_WORDS = {"umunwa", "munwa", "imirwa"}  # speech-to-text guesses: fine after a book, not alone


def _unknown_chapter_before(tokens: list[str], i: int) -> bool:
    """'... X cya gatatu, umurongo wa 5' where X was not understood as a book:
    a new chapter was named, so the old context must not be used."""
    for k in range(max(1, i - 4), i):
        if tokens[k - 1] in {"cya", "ca", "cy", "ya"} and parse_number(tokens, k, False) \
                and (k < 2 or tokens[k - 2] not in VERSE_WORDS | CHAPTER_WORDS):
            return True
        # '... <unknown word> cumi na gatandatu umurongo wa 30': a chapter number
        # said right before 'umurongo', after a word we did not understand
        r = parse_number(tokens, k, False)
        if r and k + r[1] == i and tokens[k - 1] not in VERSE_WORDS | CHAPTER_WORDS | LINKERS \
                | RANGE_WORDS | {"na", "n", "ku", "kuri", "uwa"}:
            return True
    return False


def _prefix_number(tokens: list[str], i: int) -> tuple[int, int] | None:
    """Book number said before the name: '1 Abakorinto', 'icya kabiri cya Samweli'."""
    if i >= 1 and tokens[i - 1] in ("1", "2", "3"):
        return int(tokens[i - 1]), i - 1
    if i >= 3 and tokens[i - 3] in ("icya", "igitabo", "ica") and tokens[i - 1] in ("cya", "cy", "ca"):
        n = ORDINAL_BOOK_NUM.get(tokens[i - 2])
        if n:
            return n, i - 3
    return None


def find_references(text_or_tokens, ctx: Context | None = None) -> tuple[list[Reference], Context]:
    """Return references found in the text and the updated context."""
    tokens = tokenize(text_or_tokens) if isinstance(text_or_tokens, str) else list(text_or_tokens)
    ctx = Context(ctx.osis, ctx.chapter, ctx.verse) if ctx else Context()
    refs: list[Reference] = []
    n = len(tokens)
    i = 0
    while i < n:
        m = _match_book(tokens, i)
        if m:
            (kind, val), ln, conf = m
            start = i
            j = i + ln
            osis = None
            bare = False
            if kind == "book":
                osis = val
            else:
                mapping = NUMBERED_BASES[val]
                pref = _prefix_number(tokens, i)
                if pref and pref[0] in mapping:
                    osis, start = mapping[pref[0]], pref[1]
                else:
                    # suffix: "Abakorinto ya mbere", "Petero iya 2", "Yohana wa mbere"
                    if j + 1 < n and tokens[j] in LINKERS and tokens[j + 1] in ORDINAL_BOOK_NUM:
                        num = ORDINAL_BOOK_NUM[tokens[j + 1]]
                        after = _parse_chapter_verse(tokens, j + 2, allow_linker=False)
                        if not after and not (val.startswith("yoh") and num > 1):
                            # "Samweli wa mbere cumi na karindwi" = 1 Samuel 17 (chapter only).
                            # 2/3 John have one chapter, so there it is John 2/3 instead.
                            after = parse_number(tokens, j + 2, False)
                            bare = bool(after)
                        if after and num in mapping:
                            osis, j = mapping[num], j + 2
                    if osis is None:
                        if val in ("yohana", "yohani", "yoana", "yohane"):
                            osis = "John"
                        else:
                            osis = mapping[1]
                            conf *= 0.8
            cv = _parse_chapter_verse(tokens, j, allow_linker=True,
                                      bare_chapter_ok=bare or osis in BARE_CHAPTER_BOOKS)
            if cv:
                ch, vs, ve, j2 = cv
                refs.append(Reference(osis, ch, vs, ve, start, j2, conf, "explicit"))
                ctx = Context(osis, ch, vs)
                i = j2
                continue
            if i >= 1 and tokens[i - 1] in BOOK_INTRO:
                ctx = Context(osis, None, None)   # "mu gitabo cya Yesaya" ...
            i = j
            continue

        t = tokens[i]
        # "igice cya gatanu [umurongo wa 3]" with book from context
        if t in CHAPTER_WORDS and ctx.osis:
            cv = _parse_chapter_verse(tokens, i, allow_linker=False)
            if cv:
                ch, vs, ve, j2 = cv
                refs.append(Reference(ctx.osis, ch, vs, ve, i, j2, 0.8, "context"))
                ctx = Context(ctx.osis, ch, vs)
                i = j2
                continue
        # "umurongo wa 17" with book+chapter from context
        if t in VERSE_WORDS and ctx.osis and ctx.chapter and t not in WEAK_VERSE_WORDS \
                and not _unknown_chapter_before(tokens, i):
            v = _parse_verse_phrase(tokens, i)
            if v and 1 <= v[0] <= MAX_VERSE:
                vs, j2 = v
                rng = _parse_range(tokens, j2, vs)
                ve = None
                if rng:
                    ve, j2 = rng
                refs.append(Reference(ctx.osis, ctx.chapter, vs, ve, i, j2, 0.75, "context"))
                ctx = Context(ctx.osis, ctx.chapter, vs)
                i = j2
                continue
        i += 1
    return refs, ctx


__all__ = ["Reference", "Context", "find_references", "UNITS"]
