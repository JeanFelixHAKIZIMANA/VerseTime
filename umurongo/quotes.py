"""Detect quoted or closely paraphrased verses in transcript text.

Offline, no neural model: a character 4-gram index (robust to ASR spelling
errors and Kinyarwanda word endings) finds candidate verses, then RapidFuzz
re-ranks them by fuzzy substring similarity.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rapidfuzz import fuzz

from .bible import Bible, Verse
from .textutil import normalize, words

N = 4


def _grams(text_words: list[str]) -> set[str]:
    out = set()
    for w in text_words:
        w = f"_{w}_"
        if len(w) <= N:
            out.add(w)
        else:
            out.update(w[k:k + N] for k in range(len(w) - N + 1))
    return out


@dataclass
class QuoteMatch:
    verse: Verse
    score: float      # 0..100
    margin: float     # score gap to the next best verse


class QuoteIndex:
    def __init__(self, bible: Bible, cache_dir: str | Path | None = None):
        self.bible = bible
        self.verses = bible.all_verses()
        self.norm_texts = [normalize(v.text) for v in self.verses]
        self._build(cache_dir)

    def _build(self, cache_dir):
        key = hashlib.sha1(("|".join(self.norm_texts[:50]) + str(len(self.verses))).encode()).hexdigest()[:12]
        cache = Path(cache_dir) / f"quoteidx-{key}.npz" if cache_dir else None
        if cache and cache.exists():
            z = np.load(cache, allow_pickle=True)
            self.vocab = dict(zip(z["grams"].tolist(), range(len(z["grams"]))))
            self.indptr, self.postings, self.vlen = z["indptr"], z["postings"], z["vlen"]
        else:
            vocab: dict[str, int] = {}
            per_gram: list[list[int]] = []
            vlen = np.zeros(len(self.verses), dtype=np.float32)
            for vi, t in enumerate(self.norm_texts):
                gs = _grams(t.split())
                vlen[vi] = len(gs)
                for g in gs:
                    gid = vocab.get(g)
                    if gid is None:
                        gid = vocab[g] = len(per_gram)
                        per_gram.append([])
                    per_gram[gid].append(vi)
            lens = np.array([len(p) for p in per_gram], dtype=np.int64)
            self.indptr = np.concatenate([[0], np.cumsum(lens)])
            self.postings = np.fromiter((v for p in per_gram for v in p), dtype=np.int32, count=int(lens.sum()))
            self.vocab, self.vlen = vocab, vlen
            if cache:
                cache.parent.mkdir(parents=True, exist_ok=True)
                np.savez(cache, grams=np.array(list(vocab), dtype=object), indptr=self.indptr,
                         postings=self.postings, vlen=vlen)
        n = len(self.verses)
        df = np.diff(self.indptr).astype(np.float32)
        self.idf = np.log((n + 1) / (df + 1)).astype(np.float32)
        self.max_df = max(50, int(0.05 * n))

    def candidates(self, text: str, k: int = 25) -> list[int]:
        q = _grams(words(text))
        scores = np.zeros(len(self.verses), dtype=np.float32)
        used = 0
        for g in q:
            gid = self.vocab.get(g)
            if gid is None:
                continue
            a, b = self.indptr[gid], self.indptr[gid + 1]
            if b - a > self.max_df:
                continue  # too common to be useful
            scores[self.postings[a:b]] += self.idf[gid]
            used += 1
        if used == 0:
            return []
        scores /= np.sqrt(self.vlen + 1.0)
        k = min(k, len(scores))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[scores[top] > 0]
        return top[np.argsort(-scores[top])].tolist()

    def search(self, text: str, k: int = 5) -> list[QuoteMatch]:
        """Rank verses by how well `text` matches some part of them (or vice versa)."""
        qn = normalize(text)
        if len(qn) < 12:
            return []
        scored = []
        for vi in self.candidates(qn, k=40):
            vt = self.norm_texts[vi]
            s = fuzz.partial_ratio(qn, vt)
            # penalise matches where only a tiny slice of a long query matched a short verse
            short, long_ = sorted((len(qn), len(vt)))
            coverage = min(1.0, short / max(1, long_) * 2.5)
            s = s * (0.85 + 0.15 * coverage)
            scored.append((s, vi))
        scored.sort(reverse=True)
        out = []
        for idx, (s, vi) in enumerate(scored[:k]):
            nxt = scored[idx + 1][0] if idx + 1 < len(scored) else 0.0
            out.append(QuoteMatch(self.verses[vi], float(s), float(s - nxt)))
        return out

    def score_verses(self, text: str, verses) -> list[tuple[float, object]]:
        """Score `text` against a few given verses only (cheap; used to follow a reading)."""
        qn = normalize(text)
        out = []
        for v in verses:
            vt = normalize(v.text)
            out.append((float(fuzz.partial_ratio(qn, vt)) if len(qn) >= 15 else 0.0, v))
        out.sort(key=lambda x: -x[0])
        return out

    def best_quote(self, recent_text: str, min_score: float = 82.0, min_words: int = 6) -> QuoteMatch | None:
        """Look for a verse being read aloud in the last part of the transcript."""
        ws = words(recent_text)
        if len(ws) < min_words:
            return None
        best = None
        for size in (8, 14, 22):
            if len(ws) < min(size, min_words):
                continue
            window = " ".join(ws[-size:])
            res = self.search(window, k=2)
            if not res:
                continue
            m = res[0]
            # longer windows need less score; short windows must be near-exact
            need = min_score + (6 if size <= 8 else 0)
            if m.score >= need and (best is None or m.score > best.score):
                best = m
        return best


__all__ = ["QuoteIndex", "QuoteMatch"]
