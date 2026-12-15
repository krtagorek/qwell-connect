"""Claude decision engine: reads one event plus relationship memory and returns a structured
recommendation. It never sends anything; policy.py decides what is allowed.

Model: QWELL_MODEL env var (default claude-opus-5-5 at low effort). Set QWELL_OFFLINE=1 to use
the labelled rule-based fallback with no API calls.
"""
import json
import os
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

MODEL = os.environ.get("QWELL_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("QWELL_EFFORT", "low")
PRICES = {"claude-opus-5-5": (4.00, 20.00), "claude-sonnet-5-5": (2.00, 10.00), "claude-haiku-5-5": (0.10, 0.50)}

SYSTEM = """You are QWELL Connect, the relationship assistant for QWELL Community Foundation, an Austin LGBTQIA+ nonprofit that runs the GREATER app. You read one incoming event plus what QWELL already knows about the relationship, and recommend ONE next action for QWELL's Executive Director to review.

Rules you must follow:
- Only state facts present in the event or memory. Quote the exact words behind each call in evidence_quotes (verbatim substrings).
- memory_updates record what the person actually said. Never infer financial capacity, wealth, income, politics or identity. A gift amount is history, not proof of capacity. Only record a stated_range if the person wrote a dollar amount or range themselves.
- Never promise sponsorship terms, naming rights, prices, member identities, a tax ID or any number not in the data. If the event asks for any of those, choose action_type "escalate" and owner_role "Executive Director", and leave the draft empty.
- A request for an existing document (for example an overview of the public sponsor tiers you are given) is routine: draft the reply. Escalate only for terms, prices or commitments beyond the data. If you escalate out of caution, still write the draft so the Executive Director can decide quickly.
- If someone asked to stop contact or to pause a kind of message, respect it: choose "no_action" for that purpose.
- Purposes: fundraising_appeals (any ask for money), program_updates (news, no ask), direct_reply (a one-to-one answer to a message the person sent), volunteer_asks, event_invites.
- Drafts: warm, plain, direct, short (under 140 words), written to one person, signed "QWELL". Write QWELL in capitals and call the app GREATER. Say what happens next. Use only numbers that appear in the data given. No opt-out footer: the system adds it.
- If the message suggests someone may be in crisis, do not counsel: choose "escalate" with owner_role "a person on the team"."""


class MemoryUpdate(BaseModel):
    field: Literal["request", "interest", "commitment", "preference_note", "expressed_interest", "stated_range",
                   "availability", "other"]
    value: str
    quote: str = Field(description="verbatim words from the event that support this")


class Recommendation(BaseModel):
    event_summary: str
    memory_updates: list[MemoryUpdate]
    action_type: Literal["send_reply", "send_thank_you", "send_program_update", "send_appeal", "follow_up",
                         "escalate", "no_action"]
    purpose: Literal["fundraising_appeals", "program_updates", "volunteer_asks", "event_invites", "direct_reply", "none"]
    rationale: str
    evidence_quotes: list[str]
    owner_role: str
    next_step: str
    follow_up_date: Optional[str] = Field(description="YYYY-MM-DD or null")
    draft_subject: Optional[str]
    draft_body: Optional[str]


def _client():
    import anthropic
    return anthropic.Anthropic(timeout=90.0, max_retries=2)


def recommend(task: str, context: dict) -> tuple[Recommendation, dict]:
    """Return (recommendation, meta) where meta has model, tokens and cost."""
    if os.environ.get("QWELL_OFFLINE") == "1":
        return _offline(task, context), {"model": "offline-rules (no AI)", "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    client = _client()
    msg = f"TASK: {task}\n\nCONTEXT (JSON):\n{json.dumps(context, indent=1, default=str)}"
    resp = client.messages.parse(
        model=MODEL, max_tokens=8000, system=SYSTEM,
        output_config={"effort": EFFORT},
        messages=[{"role": "user", "content": msg}],
        output_format=Recommendation,
    )
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        raise RuntimeError(f"Claude returned no recommendation (stop_reason={resp.stop_reason})")
    pin, pout = PRICES.get(MODEL, (4.0, 20.0))
    u = resp.usage
    meta = {"model": MODEL, "effort": EFFORT, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
            "cost_usd": round(u.input_tokens / 1e6 * pin + u.output_tokens / 1e6 * pout, 5)}
    return resp.parsed_output, meta


def verify_quotes(rec: Recommendation, source_text: str):
    """Drop memory updates whose quote isn't verbatim in the source, and stated ranges with no $ amount."""
    norm = lambda s: re.sub(r"\s+", " ", s or "").strip().lower()
    src = norm(source_text)
    kept, dropped = [], []
    for m in rec.memory_updates:
        ok = norm(m.quote) and norm(m.quote) in src
        if m.field == "stated_range" and not re.search(r"\$\s?\d", m.quote):
            ok = False
        (kept if ok else dropped).append(m)
    rec.memory_updates = kept
    rec.evidence_quotes = [q for q in rec.evidence_quotes if norm(q) in src] or rec.evidence_quotes[:0]
    return dropped


def _offline(task, ctx) -> Recommendation:
    """Labelled fallback so the demo runs without credits. Generic rules, not per-scenario answers."""
    text = ctx.get("event", {}).get("text", "")
    first = re.split(r"(?<=[.!?])\s", text)[0] if text else ""
    want = ctx.get("requested_purpose", "direct_reply")
    ups = []
    if re.search(r"give more|do more|larger", text, re.I):
        ups.append(MemoryUpdate(field="expressed_interest", value="may give more later; no amount stated",
                                quote=re.search(r"[^.!?]*(give more|do more)[^.!?]*", text, re.I).group(0).strip()))
    name = ctx.get("relationship", {}).get("first_name") or "there"
    body = ctx.get("draft_hint") or f"Hi {name},\n\nThank you for your note. We read it and wanted to reply personally.\n\nQWELL"
    return Recommendation(event_summary=first[:160], memory_updates=ups,
                          action_type="send_reply" if want == "direct_reply" else "send_program_update",
                          purpose=want, rationale="Offline rule-based fallback (no AI call).",
                          evidence_quotes=[first] if first else [], owner_role="Executive Director",
                          next_step="Review the draft", follow_up_date=None,
                          draft_subject=ctx.get("subject_hint") or "A note from QWELL", draft_body=body)
