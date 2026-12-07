"""The hub: transcript in, verse suggestions and projector state out."""
from __future__ import annotations

import itertools
import logging
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Callable

from .bible import Bible, Verse
from .books import BY_OSIS
from .quotes import QuoteIndex
from .refparser import Context, Reference, find_references
from .textutil import tokenize

log = logging.getLogger("umurongo.core")
_ids = itertools.count(1)

MAX_VERSES_ON_SCREEN = 4  # default; settings["max_verses"] overrides


@dataclass
class Suggestion:
    id: int
    kind: str            # explicit | context | quote | online | manual
    osis: str
    chapter: int
    verse: int
    verse_end: int
    confidence: float
    label: str
    verses: list[dict]
    secondary: list[dict] = field(default_factory=list)
    note: str = ""
    ts: float = field(default_factory=time.time)


class Hub:
    def __init__(self, bible: Bible, secondary: Bible | None, settings: dict,
                 quote_index: QuoteIndex | None = None):
        self.bible = bible
        self.secondary = secondary
        self.settings = settings
        self.quotes = quote_index
        self.lock = threading.RLock()
        self.transcript: deque[dict] = deque(maxlen=400)
        self.suggestions: deque[Suggestion] = deque(maxlen=60)
        self.current: Suggestion | None = None
        self.blank = False
        self.ctx = Context()
        self.ctx_time = 0.0
        self.tokens: list[str] = []
        self._emitted_starts: dict[int, int] = {}   # global token start -> suggestion id
        self._recent_keys: dict[tuple, float] = {}
        self.listeners: list[Callable[[str, dict], None]] = []
        self.online = None  # OnlineAssistant, set by server

    # --- events ----------------------------------------------------------
    def emit(self, kind: str, data: dict) -> None:
        for fn in list(self.listeners):
            try:
                fn(kind, data)
            except Exception:
                log.exception("listener failed")

    # --- building suggestions ------------------------------------------
    def build(self, kind: str, osis: str, chapter: int, verse: int | None, verse_end: int | None,
              confidence: float, note: str = "") -> Suggestion | None:
        if osis not in BY_OSIS:
            return None
        start = verse or 1
        end = verse_end or start
        verses = self.bible.get_range(osis, chapter, start, min(end, start + 30))
        if not verses:
            return None  # reference does not exist in this Bible (or ASR mistake)
        book = BY_OSIS[osis]
        label = f"{book.kin} {chapter}:{verses[0].verse}"
        if len(verses) > 1:
            label += f"-{verses[-1].verse}"
        sec = []
        if self.secondary:
            sec = [{"v": v.verse, "text": v.text}
                   for v in self.secondary.get_range(osis, chapter, verses[0].verse, verses[-1].verse)]
        return Suggestion(next(_ids), kind, osis, chapter, verses[0].verse, verses[-1].verse,
                          round(confidence, 2), label, [{"v": v.verse, "text": v.text} for v in verses],
                          sec, note)

    def _recently(self, key: tuple, window: float) -> bool:
        t = self._recent_keys.get(key)
        return t is not None and time.time() - t < window

    def _publish(self, s: Suggestion, auto: bool, replace_id: int | None = None) -> None:
        key = (s.osis, s.chapter, s.verse, s.verse_end)
        self._recent_keys[key] = time.time()
        if replace_id is not None:
            for i, old in enumerate(self.suggestions):
                if old.id == replace_id:
                    s.id = replace_id
                    self.suggestions[i] = s
                    break
            else:
                self.suggestions.append(s)
        else:
            self.suggestions.append(s)
        self.emit("suggestion", asdict(s))
        if auto:
            self.show(s)

    def _auto_for(self, kind: str, conf: float) -> bool:
        mode = self.settings.get("auto_show", "explicit")
        if mode == "off":
            return False
        if mode == "all":
            return conf >= 0.7
        return kind in ("explicit", "context") and conf >= 0.85

    # --- input -------------------------------------------------------------
    def add_text(self, text: str, source: str = "asr") -> None:
        text = text.strip()
        if not text:
            return
        with self.lock:
            entry = {"t": time.time(), "text": text, "source": source}
            self.transcript.append(entry)
            self.emit("transcript", entry)

            # context goes stale after a few minutes of no references
            if time.time() - self.ctx_time > self.settings.get("context_timeout_s", 300):
                self.ctx = Context()

            before = len(self.tokens)
            self.tokens.extend(tokenize(text))
            win_start = max(0, before - 14)
            refs, new_ctx = find_references(self.tokens[win_start:], self._ctx_at_window())
            found_explicit = False
            for r in refs:
                gs, ge = r.start + win_start, r.end + win_start
                if ge <= before:
                    continue  # entirely in text we already processed
                replace = self._emitted_starts.get(gs) if gs < before else None
                s = self.build(r.source, r.osis, r.chapter, r.verse, r.verse_end, r.confidence)
                if not s:
                    continue
                key = (s.osis, s.chapter, s.verse, s.verse_end)
                if replace is None and self._recently(key, 30):
                    continue
                found_explicit = True
                self._emitted_starts[gs] = s.id if replace is None else replace
                if self._continues(s):
                    # "... umurongo wa kabiri" while verse 1 is on screen: add it below
                    self._publish(s, False, replace)
                    self.extend_to(s)
                    continue
                auto = self._auto_for(r.source, r.confidence) or self._same_chapter(s)
                if r.verse is None and not self._same_chapter(s):
                    auto = False  # "Yohana igice cya 3" alone: wait for the verse number
                self._publish(s, auto and not self._is_current(s), replace)
            self.ctx = new_ctx
            if refs:
                self.ctx_time = time.time()
            # keep token list bounded
            if len(self.tokens) > 4000:
                drop = len(self.tokens) - 2000
                self.tokens = self.tokens[drop:]
                self._emitted_starts = {k - drop: v for k, v in self._emitted_starts.items() if k >= drop}

            recent = self.recent_text(40)
            if self.quotes and not found_explicit and not self._follow_reading(text):
                self._check_quote(recent)
            if self.online:
                hint = self.current.label if self.current else ""
                self.online.submit(self.recent_text(80), hint)

    def _ctx_at_window(self) -> Context:
        # Context as it was before the re-parsed window; re-parsing re-applies
        # any reference inside the window, so using the latest context is fine.
        return self.ctx

    def recent_text(self, n_words: int) -> str:
        words: list[str] = []
        for e in reversed(self.transcript):
            words = e["text"].split() + words
            if len(words) >= n_words:
                break
        return " ".join(words[-n_words:])

    def _on_screen(self, s: Suggestion) -> bool:
        """Is this verse already part of what the projector shows?"""
        c = self.current
        return bool(c and not self.blank and c.osis == s.osis and c.chapter == s.chapter
                    and c.verse <= s.verse and s.verse_end <= c.verse_end)

    def _is_current(self, s: Suggestion) -> bool:
        c = self.current
        return bool(c and (c.osis, c.chapter, c.verse, c.verse_end) == (s.osis, s.chapter, s.verse, s.verse_end))

    FOLLOW_MIN_SCORE = 78

    def _follow_reading(self, newest: str) -> bool:
        """While a passage is on screen, first compare what was just said with the
        verses on screen and the next two verses. If it matches, we know where the
        reader is without searching the whole Bible. Returns True when handled."""
        c = self.current
        if not (c and not self.blank and self.settings.get("auto_follow", True)):
            return False
        ws = newest.split()
        text = newest if len(ws) >= 4 else self.recent_text(8)
        on_screen = self.bible.get_range(c.osis, c.chapter, c.verse, c.verse_end)
        upcoming = self.bible.get_range(c.osis, c.chapter, c.verse_end + 1, c.verse_end + 2)
        scored = self.quotes.score_verses(text, on_screen + upcoming)
        if not scored or scored[0][0] < self.FOLLOW_MIN_SCORE:
            return False
        score, v = scored[0]
        if v.verse > c.verse_end:
            s = self.build("follow", c.osis, c.chapter, v.verse, None, score / 100.0,
                           note=f"next verse {score:.0f}%")
            if s:
                self._recent_keys[(s.osis, s.chapter, s.verse, s.verse_end)] = time.time()
                self.emit("suggestion", asdict(s))
                self.suggestions.append(s)
                self.extend_to(s)
        return True  # still reading the passage on screen: no full search needed

    def _check_quote(self, recent: str) -> None:
        bar = float(self.settings.get("quote_show_score") or 75)
        m = self.quotes.best_quote(recent, min_score=bar)
        if not m:
            return
        v: Verse = m.verse
        s = self.build("quote", v.osis, v.chapter, v.verse, None, m.score / 100.0,
                       note=f"match {m.score:.0f}%")
        if not s or self._on_screen(s) or self._recently((s.osis, s.chapter, s.verse, s.verse_end), 90):
            return
        if self._continues(s):
            self._publish(s, False)
            self.extend_to(s)
            return
        mode = self.settings.get("auto_show", "explicit")
        # A match is trusted when it is clearly better than the next-best verse
        # (margin). Wrong matches seen in real sermons score up to ~82% but with a
        # margin under 5; right ones have margins of 10+.
        auto = mode != "off" and (self._same_chapter(s)
                                  or (m.score >= 90 and m.margin >= 5)
                                  or (m.score >= bar and m.margin >= (6 if mode == "all" else 10)))
        self._publish(s, auto)

    def add_online_refs(self, refs: list[dict]) -> None:
        with self.lock:
            for r in refs:
                s = self.build("online", r["book"], r["chapter"], r["verse_start"], r.get("verse_end"),
                               float(r.get("confidence", 0.7)), note=r.get("reason", ""))
                if s and not self._is_current(s) and not self._recently(
                        (s.osis, s.chapter, s.verse, s.verse_end), 120):
                    self._publish(s, False)

    # --- projector control -------------------------------------------------
    def max_verses(self) -> int:
        return max(1, int(self.settings.get("max_verses") or MAX_VERSES_ON_SCREEN))

    def _same_chapter(self, s: Suggestion) -> bool:
        c = self.current
        return bool(c and not self.blank and c.osis == s.osis and c.chapter == s.chapter)

    def _continues(self, s: Suggestion) -> bool:
        """Is `s` the next verse(s) after what is on screen (reading on)?"""
        c = self.current
        return bool(self.settings.get("auto_follow", True) and self._same_chapter(s)
                    and c.verse_end < s.verse_end and c.verse <= s.verse <= c.verse_end + 2)

    def extend_to(self, s: Suggestion) -> None:
        """Keep the verses already on screen and add the new ones below them.
        When there are more than `max_verses`, the oldest scroll off the top."""
        c = self.current
        end = max(c.verse_end, s.verse_end)
        start = max(c.verse, end - self.max_verses() + 1)
        ext = self.build(s.kind, s.osis, s.chapter, start, end, s.confidence, s.note)
        if ext:
            self.show(ext)

    def show(self, s: Suggestion) -> None:
        with self.lock:
            n = self.max_verses()
            if len(s.verses) > n:
                s = self.build(s.kind, s.osis, s.chapter, s.verse, s.verse + n - 1,
                               s.confidence, s.note) or s
            self.current = s
            self.blank = False
            self.ctx = Context(s.osis, s.chapter, s.verse_end)
            self.ctx_time = time.time()
            self.emit("display", self.display_state())

    def show_id(self, sid: int) -> bool:
        for s in self.suggestions:
            if s.id == sid:
                self.show(s)
                return True
        return False

    def show_ref(self, osis: str, chapter: int, verse: int | None, verse_end: int | None = None) -> bool:
        s = self.build("manual", osis, chapter, verse, verse_end, 1.0)
        if s:
            self.show(s)
        return bool(s)

    def step(self, direction: int) -> bool:
        """Next/previous verse (or block of verses) from what is on screen."""
        c = self.current
        if not c:
            return False
        anchor = c.verse_end if direction > 0 else c.verse
        nb = self.bible.neighbour(c.osis, c.chapter, anchor, direction)
        if not nb:
            return False
        if direction > 0 and nb.osis == c.osis and nb.chapter == c.chapter:
            # Next: add the next verse below, the oldest scrolls off when full
            start = max(c.verse, nb.verse - self.max_verses() + 1)
            s = self.build("manual", nb.osis, nb.chapter, start, nb.verse, 1.0)
        elif direction < 0 and nb.osis == c.osis and nb.chapter == c.chapter:
            # Prev: move the window back one verse
            s = self.build("manual", nb.osis, nb.chapter, nb.verse, c.verse_end - 1 if c.verse_end > c.verse else nb.verse, 1.0)
        else:
            s = self.build("manual", nb.osis, nb.chapter, nb.verse, None, 1.0)
        if s:
            self.show(s)
        return bool(s)

    def clear(self) -> None:
        with self.lock:
            self.blank = True
            self.emit("display", self.display_state())

    def display_state(self) -> dict:
        c = self.current
        return {
            "blank": self.blank or c is None,
            "suggestion": asdict(c) if c else None,
            "bible": self.bible.name,
            "secondary_bible": self.secondary.name if self.secondary else None,
            "style": self.settings.get("display", {}),
        }

    def state(self) -> dict:
        return {
            "display": self.display_state(),
            "transcript": list(self.transcript)[-80:],
            "suggestions": [asdict(s) for s in list(self.suggestions)[-30:]],
            "settings": self.settings,
        }


def parse_typed_reference(text: str) -> Reference | None:
    refs, _ = find_references(text)
    return refs[0] if refs else None
