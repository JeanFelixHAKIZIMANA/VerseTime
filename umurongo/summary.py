"""After the service: a short sermon summary in Kinyarwanda (needs internet).

Uses Claude to read the speech-to-text transcript (which has recognition
errors) and the list of verses that were shown, and writes:
  - Insanganyamatsiko: the main topic
  - Ibyo kwibuka: what to remember (3-5 points)
  - Igikorwa: one practice to start in daily life
The verse list itself is always produced offline.
"""
from __future__ import annotations

import json
import logging

log = logging.getLogger("umurongo.summary")

MODEL = "claude-opus-5-5"

SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string"},
        "remember": {"type": "array", "items": {"type": "string"}},
        "practice": {"type": "string"},
    },
    "required": ["topic", "remember", "practice"],
    "additionalProperties": False,
}

SYSTEM = (
    "You summarise church sermons from Rwanda for the congregation's WhatsApp group. "
    "You get an automatic Kinyarwanda speech-to-text transcript (it contains recognition "
    "errors; infer the intended words) and the Bible passages shown during the sermon. "
    "Write everything in natural, correct Kinyarwanda, warm and simple, faithful to what the "
    "preacher actually said; do not add teaching that is not in the sermon. "
    "topic: the main message in one sentence. remember: 3 to 5 short points to remember. "
    "practice: one concrete thing to start practising in daily life this week, one or two sentences."
)


def make_summary(transcript: str, verses: list[str], api_key: str | None = None) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    words = transcript.split()
    if len(words) > 30000:  # keep very long services within limits
        transcript = " ".join(words[:15000] + ["..."] + words[-15000:])
    prompt = ("Bible passages shown: " + (", ".join(verses) or "none") +
              "\n\nTranscript:\n" + transcript)
    with client.messages.stream(
        model=MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
    ) as stream:
        resp = stream.get_final_message()
    if resp.stop_reason == "refusal":
        raise RuntimeError("The summary was refused")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    return json.loads(text)


def format_summary(date: str, s: dict | None, verses: list[str]) -> str:
    """Plain text ready to paste into WhatsApp."""
    out = [f"*Inyigisho yo ku wa {date}*", ""]
    if s:
        out += [f"*Insanganyamatsiko:* {s['topic']}", "", "*Ibyo kwibuka:*"]
        out += [f"• {p}" for p in s["remember"]]
        out += ["", f"*Igikorwa cyo gutangira:* {s['practice']}", ""]
    if verses:
        out += ["*Imirongo twasomye:*"] + [f"• {v}" for v in verses]
    return "\n".join(out).strip() + "\n"
