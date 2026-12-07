"""Canonical Bible books with Kinyarwanda names and spoken/ASR aliases.

Names come from the two main Kinyarwanda translations published by the
Bible Society in Rwanda: Bibiliya Yera (Protestant, 2001) and Bibiliya
Ntagatifu (Catholic, 2012), plus common spellings an ASR model may output.

Numbered books (1 Samweli, 2 Abami, ...) are listed by their *base* name
with `numbered=True`; the reference parser adds the number from forms like
"1 Abakorinto", "Abakorinto ya mbere", "Icya kabiri cya Samweli",
"Petero iya 2".
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Book:
    num: int            # 1..66 canonical order
    osis: str           # OSIS id, e.g. "John"
    usfm: str           # USFM id, e.g. "JHN"
    english: str
    kin: str            # display name (Bibiliya Yera spelling)
    aliases: tuple[str, ...] = field(default_factory=tuple)


# (osis, usfm, english, kinyarwanda display, extra aliases)
_RAW: list[tuple[str, str, str, str, tuple[str, ...]]] = [
    ("Gen", "GEN", "Genesis", "Itangiriro", ("intangiriro", "itanguriro", "genesi")),
    ("Exod", "EXO", "Exodus", "Kuva", ("iyimukamisiri", "iyimuka", "kuva misiri")),
    ("Lev", "LEV", "Leviticus", "Abalewi", ("abalevi", "abalewe")),
    ("Num", "NUM", "Numbers", "Kubara", ("ibarura",)),
    ("Deut", "DEU", "Deuteronomy", "Gutegeka kwa Kabiri", ("ivugururamategeko", "gutegeka", "gutegeka kabiri")),
    ("Josh", "JOS", "Joshua", "Yosuwa", ("yozuwe", "yosuwe", "yoshuwa")),
    ("Judg", "JDG", "Judges", "Abacamanza", ("abacamaza",)),
    ("Ruth", "RUT", "Ruth", "Rusi", ("ruta", "rusi", "ruti")),
    ("1Sam", "1SA", "1 Samuel", "1 Samweli", ()),
    ("2Sam", "2SA", "2 Samuel", "2 Samweli", ()),
    ("1Kgs", "1KI", "1 Kings", "1 Abami", ()),
    ("2Kgs", "2KI", "2 Kings", "2 Abami", ()),
    ("1Chr", "1CH", "1 Chronicles", "1 Ngoma", ()),
    ("2Chr", "2CH", "2 Chronicles", "2 Ngoma", ()),
    ("Ezra", "EZR", "Ezra", "Ezira", ("ezra",)),
    ("Neh", "NEH", "Nehemiah", "Nehemiya", ("nehemia",)),
    ("Esth", "EST", "Esther", "Esiteri", ("esitera", "esiteli", "esther")),
    ("Job", "JOB", "Job", "Yobu", ("yobo",)),
    ("Ps", "PSA", "Psalms", "Zaburi", ("zabuli", "amazaburi")),
    ("Prov", "PRO", "Proverbs", "Imigani", ("imigane", "imigani ya salomo")),
    ("Eccl", "ECC", "Ecclesiastes", "Umubwiriza", ("umubwirizabutumwa", "umubwiliza")),
    ("Song", "SNG", "Song of Songs", "Indirimbo ya Salomo", ("indirimbo ihebuje", "indirimbo z indirimbo", "indirimbo za salomo")),
    ("Isa", "ISA", "Isaiah", "Yesaya", ("izayi", "isaya", "yesaya")),
    ("Jer", "JER", "Jeremiah", "Yeremiya", ("yeremia", "yelemiya")),
    ("Lam", "LAM", "Lamentations", "Amaganya ya Yeremiya", ("amaganya",)),
    ("Ezek", "EZK", "Ezekiel", "Ezekiyeli", ("ezekeiyeli", "ezekiel", "ezekiyel")),
    ("Dan", "DAN", "Daniel", "Daniyeli", ("danieli", "daniel")),
    ("Hos", "HOS", "Hosea", "Hoseya", ("hozeya", "hosea")),
    ("Joel", "JOL", "Joel", "Yoweli", ("yoeli",)),
    ("Amos", "AMO", "Amos", "Amosi", ()),
    ("Obad", "OBA", "Obadiah", "Obadiya", ()),
    ("Jonah", "JON", "Jonah", "Yona", ("yonasi",)),
    ("Mic", "MIC", "Micah", "Mika", ()),
    ("Nah", "NAM", "Nahum", "Nahumu", ()),
    ("Hab", "HAB", "Habakkuk", "Habakuki", ()),
    ("Zeph", "ZEP", "Zephaniah", "Zefaniya", ("sofoniya", "zefania")),
    ("Hag", "HAG", "Haggai", "Hagayi", ()),
    ("Zech", "ZEC", "Zechariah", "Zekariya", ("zakariya", "zekaria")),
    ("Mal", "MAL", "Malachi", "Malaki", ("malakiya",)),
    ("Matt", "MAT", "Matthew", "Matayo", ("matayi", "mataio")),
    ("Mark", "MRK", "Mark", "Mariko", ("mario", "marko")),
    ("Luke", "LUK", "Luke", "Luka", ()),
    ("John", "JHN", "John", "Yohana", ("yohani", "yoana", "yohane")),
    ("Acts", "ACT", "Acts", "Ibyakozwe n'Intumwa", ("ibyakozwe", "ibyakozwe nintumwa", "ibyakozwe n intumwa", "intumwa")),
    ("Rom", "ROM", "Romans", "Abaroma", ("abanyaroma", "abaromani")),
    ("1Cor", "1CO", "1 Corinthians", "1 Abakorinto", ()),
    ("2Cor", "2CO", "2 Corinthians", "2 Abakorinto", ()),
    ("Gal", "GAL", "Galatians", "Abagalatiya", ("abanyagalati", "abagalatia", "abagalatiya")),
    ("Eph", "EPH", "Ephesians", "Abefeso", ("abanyefezi", "abefezo")),
    ("Phil", "PHP", "Philippians", "Abafilipi", ("abanyafilipi", "abafiripi")),
    ("Col", "COL", "Colossians", "Abakolosayi", ("abanyakolosi", "abakolosai")),
    ("1Thess", "1TH", "1 Thessalonians", "1 Abatesalonike", ()),
    ("2Thess", "2TH", "2 Thessalonians", "2 Abatesalonike", ()),
    ("1Tim", "1TI", "1 Timothy", "1 Timoteyo", ()),
    ("2Tim", "2TI", "2 Timothy", "2 Timoteyo", ()),
    ("Titus", "TIT", "Titus", "Tito", ()),
    ("Phlm", "PHM", "Philemon", "Filemoni", ()),
    ("Heb", "HEB", "Hebrews", "Abaheburayo", ("abeheburayo", "abehebureyi", "abaheburayi")),
    ("Jas", "JAS", "James", "Yakobo", ("yakobe",)),
    ("1Pet", "1PE", "1 Peter", "1 Petero", ()),
    ("2Pet", "2PE", "2 Peter", "2 Petero", ()),
    ("1John", "1JN", "1 John", "1 Yohana", ()),
    ("2John", "2JN", "2 John", "2 Yohana", ()),
    ("3John", "3JN", "3 John", "3 Yohana", ()),
    ("Jude", "JUD", "Jude", "Yuda", ()),
    ("Rev", "REV", "Revelation", "Ibyahishuwe", ("ibyahisuwe", "ibyahishuwe", "ibyahishurwa", "apokalipusi")),
]

# Base names (lowercase, normalized) for numbered books -> {n: osis}
NUMBERED_BASES: dict[str, dict[int, str]] = {}
_NUMBERED_ALIASES = {
    "Sam": ("samweli", "samuel", "samueli"),
    "Kgs": ("abami",),
    "Chr": ("ngoma", "amateka"),
    "Cor": ("abakorinto", "abanyakorinti", "abakorinti"),
    "Thess": ("abatesalonike", "abanyatesaloniki", "abatesaloniki"),
    "Tim": ("timoteyo", "timote", "timoteo"),
    "Pet": ("petero", "petelo"),
    "John": ("yohana", "yohani", "yoana", "yohane"),
}

BOOKS: list[Book] = []
BY_OSIS: dict[str, Book] = {}
BY_USFM: dict[str, Book] = {}

for i, (osis, usfm, en, kin, extra) in enumerate(_RAW, start=1):
    b = Book(i, osis, usfm, en, kin, extra)
    BOOKS.append(b)
    BY_OSIS[osis] = b
    BY_USFM[usfm] = b

for stem, names in _NUMBERED_ALIASES.items():
    mapping = {n: f"{n}{stem}" for n in (1, 2, 3) if f"{n}{stem}" in BY_OSIS}
    for name in names:
        NUMBERED_BASES[name] = mapping


def by_num(n: int) -> Book:
    return BOOKS[n - 1]


def lookup_id(any_id: str) -> Book | None:
    """Resolve an OSIS id, USFM id, English or Kinyarwanda display name."""
    s = any_id.strip()
    if s in BY_OSIS:
        return BY_OSIS[s]
    if s.upper() in BY_USFM:
        return BY_USFM[s.upper()]
    low = s.lower()
    for b in BOOKS:
        if low in (b.english.lower(), b.kin.lower(), b.osis.lower()):
            return b
    return None
