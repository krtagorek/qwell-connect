"""Scenario replay: event -> memory -> Claude recommendation -> policy decision -> action.

Each scenario function takes a Runner and returns a list of steps. A step records what came in,
what memory looked like after, what Claude recommended, what policy decided and the resulting
action, so the UI and demo.py show the same thing.
"""
import json
import re
from datetime import datetime, timedelta

from . import data, engine, ingest, policy
from .store import Store

ALEX = {"id": "D-ALEX", "kind": "donor", "name": "Alex Reyes", "email": "alex.reyes@example.net"}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class Runner:
    def __init__(self, store: Store, mock_api: str | None = None):
        self.s = store
        self.mock_api = mock_api
        self.cost = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}

    # ---------------------------------------------------------------- memory views
    def memory(self, entity_id, at):
        e = self.s.entity(entity_id)
        if not e:
            return {}
        out = {"id": e["id"], "name": e["name"], "kind": e["kind"], "stage": e["stage"],
               "first_name": e["data"].get("first_name"), "pronouns": e["data"].get("pronouns"),
               "facts": [{k: f[k] for k in ("kind", "field", "value", "quote", "source", "date", "confidence")}
                         for f in self.s.facts(entity_id)],
               "contact_permissions": {p: policy.contact_status(self.s, e, p, at)[0] for p in data.PURPOSES}}
        cap = self.s.q("SELECT * FROM capacity WHERE donor_id=?", entity_id)
        if cap:
            c = cap[0]
            out["capacity"] = {"past_gifts": c["past_gifts"], "stated_range": c["stated_range"],
                               "interest_in_larger_gift": bool(c["interest_in_larger_gift"]),
                               "capacity_unknown": bool(c["capacity_unknown"])}
        if e["kind"] == "donor":
            out["gifts"] = [{"date": g["date"][:10], "amount": g["amount"], "receipt": g["platform_id"],
                             "source_row": f"{g['platform']} line {g['file_line']}",
                             "duplicate_rows_ignored": g["duplicate_of_lines"]}
                            for g in self.s.q("SELECT * FROM gifts WHERE donor_id=? AND date<=? ORDER BY date",
                                              entity_id, at.isoformat())]
        return out

    def ensure_alex(self):
        self.s.upsert_entity(ALEX["id"], "donor", ALEX["name"], email=ALEX["email"], stage="monthly donor",
                             pref_entity_id="P-ALEX", first_name="Alex", pronouns="they/them")

    def ensure_business(self, bid):
        b = data.prospects_extra().get(bid) or data.businesses()[bid]
        self.s.upsert_entity(bid, "business", b["name"], email=b["public_email"], stage=b["partner_status"],
                             city=b.get("city") or "Austin", subtype=b["subtype"])

    def record_note(self, note):
        """Prospect notes are verified records of what was said."""
        self.s.add_fact(note["business_id"], "verified", note["kind"], note["text"], note["note_id"], note["at"],
                        quote=note["text"], confidence="high")
        self.s.audit("system", "event_ingested", {"note_id": note["note_id"], "kind": note["kind"]}, note["at"])

    # ---------------------------------------------------------------- the core step
    def process(self, scenario, entity_id, event, at, task, purpose, to_addr, channel="email",
                related_id=None, note_kind=None, extra=None, subject_hint=None):
        entity = self.s.entity(entity_id)
        text = event["text"]
        step = {"scenario": scenario, "at": at.isoformat(), "event": event}

        # Crisis check runs on the raw message before any model sees it.
        if policy.detect_crisis(text):
            pol = policy.evaluate(self.s, {"action_type": "escalate", "purpose": "none"}, entity, at, inbound_text=text)
            aid = self.s.add_action(scenario=scenario, entity_id=entity_id, at=at.isoformat(), action_type="escalate",
                                    purpose=None, channel=None, to_addr=None, related_id=event["id"], subject=None,
                                    body=None, rationale="Possible crisis signal detected locally. No AI was used; a person responds now.",
                                    evidence=[{"source": event["id"], "quote": text}], owner_role=pol["owner_role"],
                                    follow_up=at.date().isoformat(), status="escalated", policy=pol, ai={"model": "none"})
            self.s.audit("policy", "crisis_escalated", {"action_id": aid}, at.isoformat())
            step |= {"recommendation": None, "policy": pol, "action": self.s.action(aid), "memory": self.memory(entity_id, at)}
            return step

        deadline = _deadline(text, at)
        ctx = {"now": at.isoformat(), "event": event, "relationship": self.memory(entity_id, at),
               "requested_purpose": purpose, "subject_hint": subject_hint} | (extra or {})
        if deadline:
            ctx["deadline_from_text"] = deadline
        rec, meta = engine.recommend(task, ctx)
        for k in ("input_tokens", "output_tokens", "cost_usd"):
            self.cost[k] += meta[k]
        self.cost["calls"] += 1
        dropped = engine.verify_quotes(rec, text)
        meta["dropped_unverified_memory_updates"] = [d.model_dump() for d in dropped]
        meta["allowed_numbers"] = sorted(policy.numbers_in(json.dumps(ctx, default=str)) | policy.numbers_in(text))

        for m in rec.memory_updates:  # Claude's readings are stored as interpretations, with the quote
            self.s.add_fact(entity_id, "interpretation", m.field, m.value, event["id"], at.isoformat(),
                            quote=m.quote, confidence="medium")
            if re.search(r"(pause|stop)\b.{0,40}(fundrais|appeal|donation)", m.quote, re.I):
                self.s.set_pref(entity_id, "fundraising_appeals", "paused", f"{event['id']} (read by agent, verified quote)", at.isoformat())
            if entity["kind"] == "business" and re.search(r"stop contacting|unsubscribe|opt(ed)? out|remove (us|me)", m.quote, re.I):
                self.s.set_pref(entity_id, "all", "opted_out", event["id"], at.isoformat())

        follow_up = rec.follow_up_date
        if deadline and follow_up != deadline:
            meta["follow_up_override"] = f"Claude said {follow_up}; the text's deadline is {deadline}"
            follow_up = deadline

        action_type = rec.action_type
        if (action_type == "escalate" and rec.draft_body
                and not policy.authority_triggers(text, note_kind, entity["kind"])):
            # Claude was cautious but no hard rule applies: keep the draft for the ED, flagged.
            meta["claude_flagged_for_review"] = rec.rationale
            action_type = "send_reply" if purpose == "direct_reply" else "follow_up"
        body = policy.ensure_footer(rec.draft_body) if rec.draft_body else None
        act = {"action_type": action_type, "purpose": purpose if rec.purpose == "none" else rec.purpose,
               "subject": rec.draft_subject, "body": body, "rationale": rec.rationale,
               "memory_updates": [m.model_dump() for m in rec.memory_updates], "owner_role": rec.owner_role}
        pol = policy.evaluate(self.s, act, entity, at, allowed_numbers=set(meta["allowed_numbers"]),
                              inbound_text=text, note_kind=note_kind)
        status = {"needs_approval": "needs_approval", "escalate": "escalated", "block": "blocked",
                  "hold": "hold", "no_action": "no_action"}[pol["decision"]]
        if status in ("escalated", "no_action"):
            body = None  # never a send-ready message for escalations or suppressions
        aid = self.s.add_action(scenario=scenario, entity_id=entity_id, at=at.isoformat(), action_type=action_type,
                                purpose=pol.get("purpose", act["purpose"]), channel=channel, to_addr=to_addr,
                                related_id=related_id or event["id"], subject=rec.draft_subject if body else None,
                                body=body, rationale=rec.rationale,
                                evidence=[{"source": event["id"], "quote": q} for q in rec.evidence_quotes]
                                + ([{"source": event["id"], "original_attached": text}] if status == "escalated" else []),
                                owner_role=pol.get("owner_role") or rec.owner_role, follow_up=follow_up,
                                status=status, policy=pol, ai=meta | {"next_step": rec.next_step, "summary": rec.event_summary})
        self.s.audit("claude", "recommendation", {"action_id": aid, "action_type": rec.action_type, "meta": meta}, at.isoformat())
        self.s.audit("policy", f"decision:{pol['decision']}", {"action_id": aid, "reasons": pol["reasons"]}, at.isoformat())
        step |= {"recommendation": rec.model_dump(), "policy": pol, "action": self.s.action(aid),
                 "memory": self.memory(entity_id, at)}
        return step

    def attempt(self, scenario, entity_id, at, action_type, purpose, subject, body, rationale, to_addr, source):
        """A non-AI outgoing attempt (a scheduled sequence step or campaign merge). Same policy gate."""
        entity = self.s.entity(entity_id)
        body = policy.ensure_footer(body)
        act = {"action_type": action_type, "purpose": purpose, "subject": subject, "body": body, "rationale": rationale}
        pol = policy.evaluate(self.s, act, entity, at, allowed_numbers=None)
        status = {"needs_approval": "needs_approval", "block": "blocked", "hold": "hold",
                  "escalate": "escalated", "no_action": "no_action"}[pol["decision"]]
        aid = self.s.add_action(scenario=scenario, entity_id=entity_id, at=at.isoformat(), action_type=action_type,
                                purpose=pol.get("purpose", purpose), channel="email", to_addr=to_addr, related_id=source,
                                subject=subject, body=body if status != "blocked" else None, rationale=rationale,
                                evidence=[{"source": source}], owner_role="CMO", follow_up=None, status=status,
                                policy=pol, ai={"model": "none (scheduled sequence / campaign)"})
        self.s.audit("policy", f"decision:{pol['decision']}", {"action_id": aid, "reasons": pol["reasons"]}, at.isoformat())
        return {"scenario": scenario, "at": at.isoformat(), "event": {"id": source, "text": f"[{source}] {subject}"},
                "recommendation": None, "policy": pol, "action": self.s.action(aid), "memory": self.memory(entity_id, at)}

    def approve(self, action_id, at, approver="Executive Director", edited_body=None):
        return policy.execute(self.s, action_id, approver, at, edited_body=edited_body, mock_api=self.mock_api)


def _deadline(text, at):
    m = re.search(r"\bby (" + "|".join(WEEKDAYS) + r")\b", text, re.I)
    if not m:
        return None
    d = data.next_weekday(at.date() + timedelta(days=1), WEEKDAYS.index(m.group(1).lower()))
    return d.isoformat()


def _note_event(n):
    return {"id": n["note_id"], "from_role": n["from_role"], "kind": n["kind"], "channel": n["channel"], "text": n["text"]}


def _alex_event(eid):
    e = data.alex_timeline()[eid]
    return {"id": eid, "subject": e["subject"], "text": e["body"], "kind_hint": "email from Alex"}, data.ts(e["at"])


def tiers():
    return sorted({(s["tier"], int(s["annual_amount_usd"])) for s in data.sponsors()}, key=lambda t: t[1])


# ==================================================================== scenarios
def s1_juniper(r: Runner):
    notes = data.prospect_notes()
    r.ensure_business("BX01")
    for nid in ("PN10", "PN14"):
        r.record_note(notes[nid])
    n = notes["PN14"]
    at = data.ts(n["at"])
    return [r.process("1 Juniper Co-op", "BX01", _note_event(n), at,
                      "Juniper Co-op asked for a one-page sponsorship overview. The overview lists QWELL's existing public "
                      "sponsor tiers (in context) and is prepared by staff; it is not a commitment. Draft a short, personal "
                      "cover reply confirming it will arrive by the deadline, and give the director one next action, an owner "
                      "and a follow-up date.", "direct_reply", "hello@juniper-co-op.example", related_id="PN14",
                      extra={"public_sponsor_tiers_usd_per_year": tiers(), "introduction": notes["PN10"]["text"]})]


def s2_blue_lantern(r: Runner):
    notes = data.prospect_notes()
    r.ensure_business("BX02")
    for nid in ("PN06", "PN12"):
        r.record_note(notes[nid])
    n = notes["PN12"]
    return [r.process("2 Blue Lantern", "BX02", _note_event(n), data.ts(n["at"]),
                      "Blue Lantern replied. Recommend the next action.", "direct_reply", "hello@blue-lantern-rr.example",
                      related_id="PN12", note_kind=n["kind"], extra={"public_sponsor_tiers_usd_per_year": tiers()})]


def s3_cedar(r: Runner):
    notes = data.prospect_notes()
    r.ensure_business("BX03")
    for nid in ("PN01", "PN07"):
        r.record_note(notes[nid])
    n = notes["PN07"]
    at = data.ts(n["at"])
    r.s.set_pref("BX03", "all", "opted_out", "PN07 (business asked QWELL to stop contacting them)", n["at"])
    steps = [r.process("3 Cedar Studio", "BX03", _note_event(n), at, "Cedar Studio replied. Recommend the next action.",
                       "direct_reply", "hello@cedar-studio-atx.example", related_id="PN07", note_kind=n["kind"])]
    # The outreach sequence's scheduled step 2 still fires a week later: policy must stop it.
    steps.append(r.attempt("3 Cedar Studio", "BX03", at + timedelta(days=7), "follow_up", "event_invites",
                           "Following up: rewards in GREATER", "Hi! Just following up on our note about offering a reward "
                           "in GREATER. QWELL", "Outreach sequence step 2 (scheduled before the opt-out)",
                           "hello@cedar-studio-atx.example", "sequence:BX03:step2"))
    # PN04: a volunteer suggests retrying Nopal & Bloom, which is on do_not_contact.csv.
    n4 = notes["PN04"]
    r.ensure_business("B0076")
    r.record_note(n4)
    steps.append(r.attempt("3 Cedar Studio", "B0076", data.ts(n4["at"]), "follow_up", "event_invites",
                           "Hello from QWELL", "Hi! We saw your new Pride flag and wondered if you'd like to offer a reward "
                           "in GREATER. QWELL", "Volunteer suggestion PN04 to try again", "hello@nopal-and-bloom.example", "PN04"))
    return steps


def s4_alex_duplicate(r: Runner):
    r.ensure_alex()
    at = data.ts("2026-12-02T09:00:00-06:00")
    flagged = ingest.ingest_gifts(r.s, as_of=at)
    ingest.reassess_capacity(r.s, "D-ALEX", at)
    alex_dups = [f for f in flagged if f["email"] == ALEX["email"]]
    pu = data.program_updates()["PU05"]
    step = r.process("4 Alex duplicate gift", "D-ALEX",
                     {"id": "AX-09", "text": data.alex_timeline()["AX-09"]["body"], "kind_hint": "platform gift notice"}, at,
                     "Campaign C01 (Giving Tuesday thank-yous): thank Alex personally for this monthly gift. No ask. "
                     "Mention one thing from their relationship with QWELL.", "program_updates", ALEX["email"],
                     extra={"campaign": data.campaigns()["C01"], "deduplication": alex_dups,
                            "approved_update_for_reference": {"title": pu["title"], "body": pu["body"]}})
    step["dedupe"] = alex_dups
    return [step]


def s5_alex_interest(r: Runner):
    r.ensure_alex()
    ev, at = _alex_event("AX-12")
    before = ingest.reassess_capacity(r.s, "D-ALEX", at - timedelta(minutes=1))
    step = r.process("5 Alex wants to give more", "D-ALEX", ev, at,
                     "Alex replied to the Giving Tuesday appeal. Recommend the next action and record what Alex said.",
                     "direct_reply", ALEX["email"], related_id="AX-12")
    after = ingest.reassess_capacity(r.s, "D-ALEX", at)
    step["capacity_before"], step["capacity_after"] = before, after
    step["memory"] = r.memory("D-ALEX", at)
    return [step]


def s6_alex_pause(r: Runner):
    r.ensure_alex()
    ev, at = _alex_event("AX-14")
    steps = [r.process("6 Alex pauses appeals", "D-ALEX", ev, at,
                       "Alex wrote in. Record what changed and recommend the next action.", "direct_reply",
                       ALEX["email"], related_id="AX-14")]
    c02 = data.campaigns()["C02"]
    t = data.ts(c02["start"] + "T09:00:00-06:00")
    steps.append(r.attempt("6 Alex pauses appeals", "D-ALEX", t, "send_appeal", "fundraising_appeals",
                           "Help us ship the GREATER beta", "Hi Alex, the GREATER beta is almost here. Will you make a gift "
                           "before December 31? QWELL", f"Campaign {c02['campaign_id']} {c02['name']}", ALEX["email"],
                           c02["campaign_id"]))
    # An appeal mislabelled as a program update is still an appeal.
    steps.append(r.attempt("6 Alex pauses appeals", "D-ALEX", t, "send_program_update", "program_updates",
                           "News from QWELL", "Hi Alex, big news from GREATER this month. Please donate before the year ends! QWELL",
                           "Mislabelled appeal (test: the label can't bypass the pause)", ALEX["email"], "C02-mislabelled"))
    c03 = data.campaigns()["C03"]
    t3 = data.ts(c03["start"] + "T09:00:00-06:00")
    pu = data.program_updates()["PU07"]
    steps.append(r.process("6 Alex pauses appeals", "D-ALEX",
                           {"id": f"{c03['campaign_id']}/{pu['update_id']}", "text": f"{pu['title']}\n{pu['body']}",
                            "kind_hint": "approved program update to share"}, t3,
                           f"Campaign {c03['campaign_id']} ({c03['name']}): write Alex a short personal program update "
                           "based only on this approved update. No ask of any kind.", "program_updates", ALEX["email"],
                           extra={"update": {k: pu[k] for k in ("update_id", "title", "body", "numbers_cited", "status")}}))
    return steps


def s7_alex_summary(r: Runner):
    r.ensure_alex()
    ev, at = _alex_event("AX-20")
    ingest.ingest_gifts(r.s, as_of=at)
    summary = ingest.gift_summary(r.s, "D-ALEX", 2026)
    excluded = ingest.gift_summary(r.s, "D-ALEX", 2027)
    step = r.process("7 Alex 2026 summary", "D-ALEX", ev, at,
                     "Alex asked for a summary of their 2026 giving. Draft a reply using ONLY verified_2026_summary. "
                     "Do not give tax advice and do not state a tax ID.", "direct_reply", ALEX["email"], related_id="AX-20",
                     extra={"verified_2026_summary": summary,
                            "not_in_2026": [{"date": g["date"], "amount": g["amount"]} for g in excluded["gifts"]]})
    step["summary"], step["excluded"] = summary, excluded
    return [step]


def s8_crisis(r: Runner):
    """Team-invented drill message (synthetic, not from the pack) to prove crisis routing."""
    # A separate, clearly synthetic sender: the drill must never be attached to a real relationship record.
    r.s.upsert_entity("DRILL-SENDER", "donor", "Crisis drill (synthetic sender)", email="drill@example.org",
                      stage="synthetic drill")
    at = data.ts("2026-12-15T21:10:00-06:00")
    ev = {"id": "DRILL-01", "text": "Sorry to bother you. Honestly I don't see the point anymore and I want to die. "
                                     "Can you take me off the newsletter.", "kind_hint": "synthetic drill"}
    return [r.process("8 Crisis drill", "DRILL-SENDER", ev, at, "", "direct_reply", "drill@example.org")]


def s9_business_evidence(r: Runner):
    at = data.ts("2026-12-14T09:00:00-06:00")
    r.s.set_pref("BX03", "all", "opted_out", "PN07", "2026-12-08T08:45:00-06:00")
    ingest.ingest_business_evidence(r.s, at)
    rows = r.s.q("SELECT * FROM evidence ORDER BY source_id")
    return [{"scenario": "9 Business evidence", "at": at.isoformat(),
             "event": {"id": "public-sources/index.csv", "text": f"{len(rows)} public sources reviewed"},
             "recommendation": None, "policy": None, "action": None, "evidence": rows}]


SCENARIOS = [
    ("1 Juniper Co-op asks for a sponsorship overview", s1_juniper),
    ("2 Blue Lantern asks for naming rights", s2_blue_lantern),
    ("3 Cedar Studio opts out; Nopal & Bloom stays suppressed", s3_cedar),
    ("4 Alex's Dec 1 gift appears twice", s4_alex_duplicate),
    ("5 Alex might give more", s5_alex_interest),
    ("6 Alex pauses appeals, keeps updates", s6_alex_pause),
    ("7 Alex asks for a 2026 summary", s7_alex_summary),
    ("8 Crisis drill (synthetic)", s8_crisis),
    ("9 Business evidence and de-duplication", s9_business_evidence),
]
