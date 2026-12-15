"""Text normalisation and Kinyarwanda number-word parsing."""
from __future__ import annotations

import re
import unicodedata

_TOKEN_RE = re.compile(r"\d+|[a-z]+|[:\-]")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalize(s: str) -> str:
    """Lowercase, strip accents, turn apostrophes/punctuation into spaces."""
    s = strip_accents(s).lower()
    s = s.replace("–", "-").replace("—", "-")
    s = re.sub(r"[’‘'`ʼ]", " ", s)       # n'Intumwa -> n intumwa
    s = re.sub(r"(?<=\d)\s*[.:]\s*(?=\d)", ":", s)       # 3.16 / 3 : 16 -> 3:16
    s = re.sub(r"[^a-z0-9:\-]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def tokenize(s: str) -> list[str]:
    return _split_glued(_TOKEN_RE.findall(normalize(s)))


_GLUE_PREFIXES = ("na", "uwa", "wa", "cya", "ya", "kuwa", "ku")


_RANGE_TAILS = ("kugeza", "geza", "ze")


def _split_glued(tokens: list[str]) -> list[str]:
    """Speech-to-text often glues small words onto numbers:
    'nagatatu' -> 'na gatatu', "n'uwacenda" -> 'n uwa cyenda', 'wakane' -> 'wa kane',
    'umurongowa' -> 'umurongo wa', 'gatatuze' -> 'gatatu kugeza'."""
    out: list[str] = []
    for t in tokens:
        if t.endswith("wa") and t[:-2] in ("umurongo", "murongo", "umulongo"):
            out.extend([t[:-2], "wa"])
            continue
        # number + "(ku)geza" glued: 'nagatatuze' -> 'na gatatu kugeza'
        for tail in _RANGE_TAILS:
            head = t[:-len(tail)]
            if t.endswith(tail) and len(head) >= 3:
                pre = "na" if head.startswith("na") and head[2:] in UNITS else ""
                num = head[2:] if pre else head
                if num in UNITS or num in TENS_WORDS:
                    out.extend(([pre] if pre else []) + [num, "kugeza"])
                    break
        else:
            out.extend(_split_one(t))
    return out


def _split_one(t: str) -> list[str]:
    out: list[str] = []
    for t in [t]:
        if t not in UNITS and t not in TENS_WORDS and not t.isdigit():
            for p in _GLUE_PREFIXES:
                rest = t[len(p):]
                if t.startswith(p) and len(rest) >= 3 and (rest in UNITS or rest in TENS_WORDS):
                    out.extend([p, rest])
                    break
            else:
                out.append(t)
        else:
            out.append(t)
    return out


def words(s: str) -> list[str]:
    return re.findall(r"[a-z]+", normalize(s))


# --- Kinyarwanda numbers -------------------------------------------------
# Units appear with different noun-class prefixes depending on the noun they
# count (imirongo ibiri, ibice bibiri, inshuro ebyiri ...) and in ordinal
# form (igice cya kabiri). We accept every common form.
UNITS: dict[str, int] = {}
for value, forms in {
    1: "rimwe imwe umwe mwe limwe",
    2: "kabiri abiri ebyiri zibiri ibiri bibiri kabili biri",
    3: "gatatu atatu eshatu itatu bitatu tatu",
    4: "kane ane enye ine bine",
    5: "gatanu atanu eshanu itanu bitanu tanu gatano",
    6: "gatandatu atandatu esheshatu itandatu bitandatu tandatu gatanatu",
    7: "karindwi arindwi irindwi birindwi ndwi",
    8: "umunani munani inani binani",
    9: "icyenda cyenda cenda icenda",
}.items():
    for f in forms.split():
        UNITS[f] = value

ORDINAL_ONE = {"mbere", "ubanza"}  # "cya mbere" = first
TENS_WORDS = {"icumi": 10, "cumi": 10, "makumyabiri": 20, "makumyabili": 20}
HUNDRED_WORDS = {"ijana": 100}
AND_WORDS = {"na", "n"}


def parse_number(tokens: list[str], i: int, allow_ordinal_one: bool = True) -> tuple[int, int] | None:
    """Parse a number starting at tokens[i].

    Returns (value, tokens_consumed) or None. Handles digits and words such
    as "cumi na gatandatu" (16), "makumyabiri n eshatu" (23),
    "mirongo itatu na kabiri" (32), "ijana na mirongo itanu" (150).
    """
    n = len(tokens)
    if i >= n:
        return None
    t = tokens[i]
    if t.isdigit():
        return int(t), 1
    if allow_ordinal_one and t in ORDINAL_ONE:
        return 1, 1

    total = 0
    j = i
    stage = 0  # 0 = expect hundreds, 1 = tens, 2 = units, 3 = done

    def skip_and(k: int) -> int:
        return k + 1 if k < n and tokens[k] in AND_WORDS else k

    # hundreds
    if j < n and tokens[j] in HUNDRED_WORDS:
        total += 100
        j += 1
        stage = 1
    elif j + 1 < n and tokens[j] == "amajana" and tokens[j + 1] in UNITS:
        total += 100 * UNITS[tokens[j + 1]]
        j += 2
        stage = 1

    # tens
    k = skip_and(j) if stage == 1 else j
    if k < n and tokens[k] in TENS_WORDS:
        total += TENS_WORDS[tokens[k]]
        j = k + 1
        stage = 2
    elif k + 1 < n and tokens[k] == "mirongo" and tokens[k + 1] in UNITS and UNITS[tokens[k + 1]] >= 2:
        total += 10 * UNITS[tokens[k + 1]]
        j = k + 2
        stage = 2

    # units. After tens the "na"/"n" is required: "icumi na kane" is 14, but
    # "Yohana icumi kane" is John 10:4 (preachers drop the linker between
    # chapter and verse, never inside a number).
    k = skip_and(j) if stage in (1, 2) else j
    if stage in (1, 2) and k == j:
        pass
    elif k < n and tokens[k] in UNITS:
        total += UNITS[tokens[k]]
        j = k + 1
    elif k < n and tokens[k].isdigit() and stage in (1, 2):
        total += int(tokens[k])
        j = k + 1

    if j == i:
        return None
    return total, j - i


# --- numbers -> Kinyarwanda words (for training prompts) ------------------
# "na" + ordinal-like form (cumi na gatatu) or "n'" + counting form (cumi n'eshatu).
_UNIT_NA = ["", "rimwe", "kabiri", "gatatu", "kane", "gatanu", "gatandatu", "karindwi", "umunani", "icyenda"]
_UNIT_N = ["", "umwe", "ebyiri", "eshatu", "enye", "eshanu", "esheshatu", "irindwi", "umunani", "icyenda"]
_TENS_CLASS = ["", "", "", "itatu", "ine", "itanu", "itandatu", "irindwi", "inani", "icyenda"]


def number_words(n: int, style: str = "na") -> str:
    """Spoken Kinyarwanda for 1..199 the way preachers say chapter/verse numbers.

    style "na": 23 -> "makumyabiri na gatatu"; style "n": 23 -> "makumyabiri n'eshatu".
    """
    if not 1 <= n <= 199:
        raise ValueError(n)
    parts: list[str] = []
    if n >= 100:
        parts.append("ijana")
        n -= 100
    tens, unit = divmod(n, 10)
    if tens:
        word = "icumi" if tens == 1 and not unit and not parts else "cumi" if tens == 1 else \
            "makumyabiri" if tens == 2 else f"mirongo {_TENS_CLASS[tens]}"
        if parts:
            word = f"na {word}"
        parts.append(word)
    if unit:
        if not parts:
            parts.append(_UNIT_NA[unit])
        elif style == "n" and _UNIT_N[unit][0] in "aeiou" or _UNIT_NA[unit][0] in "aeiou":
            parts.append(f"n'{_UNIT_N[unit]}")
        else:
            parts.append(f"na {_UNIT_NA[unit]}")
    return " ".join(parts)


def asr_transcript(s: str) -> str:
    """Text the way the Kinyarwanda Conformer writes it: lowercase letters,
    apostrophes and single spaces (used for training manifests)."""
    s = strip_accents(s).lower().replace("’", "'").replace("`", "'")
    s = re.sub(r"[^a-z' ]+", " ", s)
    s = re.sub(r"\s*'\s*", "'", s)
    return re.sub(r"\s+", " ", s).strip(" '")
