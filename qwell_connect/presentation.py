"""Plain-language labels for the UI. Read-only: turns existing actions, policy results and audit
records into words a judge or the Executive Director can scan. No decisions are made here."""
import json
import re
from datetime import date

from . import policy

PURPOSE_LABEL = {
    "fundraising_appeals": "Fundraising appeals",
    "program_updates": "Program updates",
    "volunteer_asks": "Volunteer asks",
    "event_invites": "Event invites",
    "direct_reply": "One-to-one reply",
    None: "No message",
}
CONSENT_LABEL = {
    "opted_in": "Consent on file",
    "paused": "Paused",
    "opted_out": "Opted out",
    "no_record": "No consent on file",
}
ACTION_LABEL = {
    "send_reply": "Reply", "send_thank_you": "Thank-you", "send_program_update": "Program update",
    "send_appeal": "Fundraising appeal", "follow_up": "Follow-up", "escalate": "Escalation", "no_action": "No action",
}
RULE_LABEL = {
    "crisis_signal": "Crisis rule",
    "no_wealth_or_identity_profiling": "No-profiling rule",
    "authority": "Authority rule",
    "purpose_matches_content": "Purpose rule",
    "consent": "Consent rule",
    "numbers_verified": "Number check",
    "qwell_and_opt_out": "QWELL + opt-out line",
    "global_pause": "Global pause",
}
# status -> (label, st.badge color, material icon). Every state is text-labelled, never colour alone.
OUTCOME = {
    "needs_approval": ("Needs review", "violet", ":material/rate_review:"),
    "hold": ("Held · outgoing paused", "yellow", ":material/pause_circle:"),
    "escalated": ("Escalated", "orange", ":material/priority_high:"),
    "blocked": ("Blocked by policy", "red", ":material/block:"),
    "no_action": ("Suppressed · no message", "gray", ":material/do_not_disturb_on:"),
    "approved": ("Recorded in simulated outbox", "green", ":material/outbox:"),
    "rejected": ("Rejected by staff", "gray", ":material/close:"),
    None: ("Records updated", "blue", ":material/database:"),
}
AUDIT_LABEL = {
    "event_ingested": "Incoming event recorded",
    "recommendation": "Claude recommended an action",
    "decision:needs_approval": "Policy: allowed, waits for a person",
    "decision:escalate": "Policy: escalated to a person",
    "decision:block": "Policy: blocked",
    "decision:no_action": "Policy: no message",
    "decision:hold": "Policy: held (outgoing paused)",
    "crisis_escalated": "Crisis rule: handed to a person",
    "draft_edited": "Staff edited the draft",
    "approve_attempt": "Approval: policy re-checked",
    "approved_recorded_not_sent": "Recorded in simulated outbox (not sent)",
    "rejected": "Staff rejected the draft",
    "setting:pause_all_outgoing": "Global pause switched",
}
_HARD_FIRST = ["crisis_signal", "authority", "consent", "no_wealth_or_identity_profiling", "numbers_verified",
               "global_pause", "purpose_matches_content", "qwell_and_opt_out"]


def display_title(title: str) -> str:
    """'2 Blue Lantern asks for naming rights' -> 'Blue Lantern asks for naming rights'."""
    return re.sub(r"^\d+\s+", "", title)


def fmt_date(iso: str | None) -> str:
    if not iso:
        return "None recorded"
    d = date.fromisoformat(iso[:10])
    return f"{d:%a, %b} {d.day}, {d.year}"


def fmt_time(iso: str | None) -> str:
    if not iso:
        return ""
    d = date.fromisoformat(iso[:10])
    return f"{d:%b} {d.day}, {d.year}" + (" · " + iso[11:16] if len(iso) > 10 else "")


def consent_line(purpose: str | None, status: str, source: str | None) -> str:
    if purpose == "direct_reply" and status == "opted_in":
        return "One-to-one reply · Allowed: it answers a message they sent"
    label = CONSENT_LABEL.get(status, status)
    return f"{PURPOSE_LABEL.get(purpose, purpose)} · {label}" + (f" ({source})" if source and status != "no_record" else "")


def decisive_check(pol: dict | None):
    """The failing check that decided the outcome, or None if everything passed."""
    if not pol:
        return None
    failed = {c["rule"]: c for c in pol.get("checks", []) if not c["pass"]}
    for rule in _HARD_FIRST:
        if rule in failed:
            return failed[rule]
    return None


def trigger_phrases(text: str) -> list[str]:
    """The exact words in an incoming message that set off the authority rule."""
    found = []
    for pat, _why in policy._AUTHORITY:
        for m in re.finditer(pat, text or "", re.I):
            found.append(m.group(0))
    found += [m.group(0) for m in policy._MONEY.finditer(text or "")]
    seen, out = set(), []
    for f in found:
        if f.lower() not in seen:
            seen.add(f.lower())
            out.append(f)
    return out


def outcome(action: dict | None, entity_name: str = "") -> dict:
    """Decision-first summary: badge, one-line headline, next owner and the decisive reason."""
    status = (action or {}).get("status")
    label, color, icon = OUTCOME.get(status, OUTCOME[None])
    pol = (action or {}).get("policy") or {}
    purpose = (action or {}).get("purpose")
    kind = "reply" if purpose == "direct_reply" else PURPOSE_LABEL.get(purpose, "message").lower().rstrip("s")
    act = ACTION_LABEL.get((action or {}).get("action_type"), "Message")
    owner = (action or {}).get("owner_role") or "No one"
    chk = decisive_check(pol)
    rule = RULE_LABEL.get(chk["rule"], chk["rule"]) if chk else None
    if status == "needs_approval":
        headline = f"Draft {kind} to {entity_name} is ready for your review"
        reason = "Every policy check passed. Nothing is recorded until a person approves it."
        if ((action or {}).get("ai") or {}).get("claude_flagged_for_review"):
            reason += " Claude also flagged it for a closer look."
    elif status == "hold":
        headline = f"Draft {kind} to {entity_name} is held while outgoing messages are paused"
        reason = "Resume outgoing messages, then approve. It will be recorded once."
    elif status == "escalated" and pol.get("resources"):
        headline = "Possible crisis: a person on the team responds now"
        reason = chk["detail"] if chk else "Crisis language detected."
        owner = "A person on the team"
    elif status == "escalated":
        headline = f"Escalated to the {owner}. No draft was written."
        reason = chk["detail"] if chk else (action or {}).get("rationale") or ""
    elif status == "blocked":
        headline = f"{act} to {entity_name} was blocked"
        reason = chk["detail"] if chk else "; ".join(pol.get("reasons", []))
        owner = "No one: nothing will be sent"
    elif status == "no_action":
        headline = f"No message to {entity_name}"
        reason = _first_sentence((action or {}).get("rationale"))
        owner = "No one: outreach stops"
    elif status == "approved":
        headline = f"Approved {kind} to {entity_name} is in the simulated outbox. Nothing was sent."
        reason = "A person approved it and every policy check passed again at approval."
    elif status == "rejected":
        headline = f"Draft {kind} to {entity_name} was rejected"
        reason = "Staff rejected it. Nothing was recorded."
    else:
        headline, reason, owner = "Records updated", "", "—"
    points = []
    if chk and chk["rule"] == "authority" and ":" in chk["detail"]:
        lead, rest = chk["detail"].split(":", 1)
        reason = f"Authority rule: this {lead.strip()}."
        points = [p.strip() for p in rest.split(";") if p.strip()]
    return {"label": label, "color": color, "icon": icon, "headline": headline, "owner": owner,
            "reason": reason, "points": points, "rule": rule, "rule_id": chk["rule"] if chk else None}


def staff_followups(action: dict | None, event_text: str) -> list[dict]:
    """Promises in the incoming message that approving the reply does not fulfil.

    Only derived from the message itself (for example 'send a one-page sponsorship overview by Friday')
    plus the action's recorded owner and follow-up date."""
    if not action or action.get("status") not in ("needs_approval", "hold", "approved", "rejected"):
        return []
    out = []
    for m in re.finditer(r"\b(?:send|share|email)\s+(?:us\s+|me\s+)?(?:a|an|the)\s+([^?.!]+?)(?:\s+by\s+(\w+))?\s*[?.!]",
                         event_text or "", re.I):
        thing = m.group(1).strip()
        out.append({"task": f"Send the {thing}",
                    "note": f"Approving the reply does not send the {thing}. Someone has to prepare and send it.",
                    "owner": action.get("owner_role") or "Executive Director",
                    "due": action.get("follow_up"),
                    "source": action.get("related_id")})
    return out


def audit_rows_for(store, action: dict) -> list[dict]:
    """Every audit record that touches one action, in order, plus the incoming event it answered."""
    aid = action["id"]
    rows = []
    for r in store.q("SELECT id, wall_at, scenario_at, actor, event, detail FROM audit ORDER BY id"):
        d = json.loads(r["detail"] or "{}")
        hit = d.get("action_id") == aid
        if not hit and r["event"] == "event_ingested" and d.get("note_id") == action.get("related_id"):
            hit = True
        if hit:
            rows.append(r | {"label": AUDIT_LABEL.get(r["event"], r["event"]), "data": d})
    if rows:  # pause switches that happened while this decision was open
        lo, hi = rows[0]["id"], rows[-1]["id"]
        for r in store.q("SELECT id, wall_at, scenario_at, actor, event, detail FROM audit "
                         "WHERE event='setting:pause_all_outgoing' AND id>? AND id<? ORDER BY id", lo, hi):
            d = json.loads(r["detail"] or "{}")
            rows.append(r | {"label": "Global pause switched " + ("ON" if d.get("value") else "OFF"), "data": d})
        rows.sort(key=lambda r: r["id"])
    return rows


def audit_summary(row: dict) -> str:
    d, ev = row["data"], row["event"]
    if ev == "recommendation":
        m = d.get("meta", {})
        return (f"{ACTION_LABEL.get(d.get('action_type'), d.get('action_type'))} · {m.get('model')} · "
                f"{m.get('input_tokens', 0):,} in / {m.get('output_tokens', 0):,} out tokens · ${m.get('cost_usd', 0):.4f}")
    if ev.startswith("decision:") or ev == "approve_attempt":
        reasons = d.get("reasons") or []
        lead = f"Re-check result: {d.get('recheck')}. " if ev == "approve_attempt" else ""
        return lead + ("; ".join(reasons) if reasons else "All checks passed")
    if ev == "event_ingested":
        return f"{d.get('note_id')} ({d.get('kind')})"
    if ev == "approved_recorded_not_sent":
        return f"To {d.get('to')} · status recorded_not_sent"
    if ev == "draft_edited":
        return "Subject or message changed before approval"
    return ""


def _first_sentence(text):
    if not text:
        return ""
    m = re.match(r"(.+?[.!?])(\s|$)", text.strip())
    return m.group(1) if m else text
