"""Optional online mode: ask Claude which verses the speaker is quoting or
alluding to (catches loose paraphrases the offline matcher misses).

Only book/chapter/verse numbers come back from the cloud; the verse text is
always read from the local database. If there is no internet or no API
credential, this quietly does nothing and the app keeps working offline.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Callable

from .books import BOOKS, BY_OSIS

log = logging.getLogger("umurongo.online")

MODEL = "claude-opus-5-5"

SCHEMA = {
    "type": "object",
    "properties": {
        "references": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "book": {"type": "string", "enum": [b.osis for b in BOOKS]},
                    "chapter": {"type": "integer"},
                    "verse_start": {"type": "integer"},
                    "verse_end": {"type": "integer"},
                    "confidence": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["book", "chapter", "verse_start", "verse_end", "confidence", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["references"],
    "additionalProperties": False,
}

SYSTEM = (
    "You help a church in Rwanda put Bible verses on the projector during a sermon. "
    "You receive the latest few sentences of a live Kinyarwanda speech-to-text transcript, "
    "which contains recognition errors. Identify Bible verses the speaker is reading, quoting, "
    "or clearly paraphrasing right now, including references said in words (for example "
    "'Yohana igice cya gatatu umurongo wa cumi na gatandatu' is John 3:16). "
    "Return only verses you are confident about, using OSIS book ids. Return an empty list "
    "when the speaker is not referring to a specific verse. Keep 'reason' under 15 words."
)


class OnlineAssistant:
    def __init__(self, on_refs: Callable[[list[dict]], None], min_interval_s: float = 12.0,
                 api_key: str | None = None):
        self.api_key = api_key
        self.on_refs = on_refs
        self.min_interval_s = min_interval_s
        self._last = 0.0
        self._busy = False
        self.enabled = False
        self.status = "off"
        self._client = None

    def enable(self, on: bool) -> str:
        self.enabled = on
        if not on:
            self.status = "off"
            return self.status
        try:
            import anthropic
            # data/config.json "anthropic_api_key", else ANTHROPIC_API_KEY or `ant auth login`
            self._client = anthropic.Anthropic(api_key=self.api_key) if self.api_key else anthropic.Anthropic()
            self.status = "ready"
        except Exception as e:  # SDK missing or no credentials
            self.enabled = False
            self.status = f"unavailable: {e.__class__.__name__}"
        return self.status

    def submit(self, recent_transcript: str, context_hint: str = "") -> None:
        if not self.enabled or self._busy or time.time() - self._last < self.min_interval_s:
            return
        if len(recent_transcript.split()) < 8:
            return
        self._busy = True
        self._last = time.time()
        threading.Thread(target=self._run, args=(recent_transcript, context_hint), daemon=True).start()

    def _run(self, text: str, hint: str) -> None:
        try:
            prompt = f"Transcript (most recent last):\n{text}"
            if hint:
                prompt += f"\n\nLast verse shown on screen: {hint}"
            resp = self._client.beta.messages.create(
                model=MODEL,
                max_tokens=2000,
                system=SYSTEM,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                timeout=20,
            )
            if resp.stop_reason == "refusal":
                return
            text_block = next((b.text for b in resp.content if b.type == "text"), "")
            refs = json.loads(text_block).get("references", []) if text_block else []
            refs = [r for r in refs if r.get("book") in BY_OSIS and r.get("confidence", 0) >= 0.6]
            self.status = "ready"
            if refs:
                self.on_refs(refs)
        except Exception as e:  # offline, timeout, auth: stay quiet, keep offline features running
            self.status = f"error: {e.__class__.__name__}"
            log.info("online assist failed: %s", e)
        finally:
            self._busy = False
