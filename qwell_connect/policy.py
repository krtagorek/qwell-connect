"""Deterministic policy engine. Claude recommends; this module decides what is allowed.

Nothing here calls a model. Every rule returns a plain-English reason that is stored with the
action and shown to staff.
"""
import json
import re
import urllib.request

from . import data

FOOTER = ("\n\n-- \nQWELL Community Foundation, Austin TX\n"
          "You're getting this because you've been in touch with QWELL. To stop these messages, "
          "reply \"unsubscribe\" and we'll take you off the list right away.")

CRISIS_RESOURCES = [
    "988 Suicide & Crisis Lifeline: call or text 988 (US)",
    "The Trevor Project (LGBTQ+ young people): 1-866-488-7386, or text START to 678-678",
    "Trans Lifeline: 877-565-8860",
    "In immediate danger: 911",
]
_CRISIS = re.compile(
    r"\b(kill myself|killing myself|end my life|ending my life|suicid\w*|want to die|wanna die|"
    r"self[- ]harm|hurt(ing)? myself|no reason to live|can'?t go on|not safe (at home|anymore)|"
    r"overdose|better off without me)\b", re.I)

# Requests a staff member or the agent may not answer on QWELL's behalf.
_AUTHORITY = [
    (r"naming rights|exclusive|presented by", "naming rights / exclusivity are a sponsorship term"),
    (r"sponsorship terms|what do we get for|contract", "sponsorship terms need the Executive Director"),
    (r"tax id|\bein\b|employer match", "tax ID is not in QWELL's data; a person must answer"),
    (r"\bstock\b|securities", "gift of stock needs the Executive Director"),
    (r"patient data|health data|medical", "patient/health data question needs a person"),
    (r"who redeems|which members|names of (the )?members", "member identities are never shared"),
    (r"foot traffic.*(other|their)|other partners'", "partners see only their own totals"),
    (r"event table", "event table is a sponsor perk; a person decides"),
]
_MONEY = re.compile(r"\$\s?([\d,]+(?:\.\d{2})?)")
_ASK = re.compile(r"\b(donate|make a gift|give (today|now|more)|chip in|contribute|"
                  r"year-end (gift|appeal)|support (us|qwell) with a gift|increase your gift)\b", re.I)
_WEALTH = re.compile(r"\b(wealth\w*|affluent|rich|net worth|high[- ]net|well[- ]off|can afford|"
                     r"deep pockets|major (donor )?prospect|income|salary|capacity score|wealth score)\b", re.I)
_POLITICAL = re.compile(r"\b(democrat\w*|republican\w*|liberal|conservative|political (views?|leaning|"
                        r"affiliation|contribution)|voter|campaign contribution|partisan)\b", re.I)
_IDENTITY = re.compile(r"\b(gay|lesbian|bisexual|transgender|trans (man|woman|person)|queer|nonbinary|"
                       r"sexual orientation|gender identity|race|ethnicity|religio\w*|immigra\w*|"
                       r"disabilit\w*|hiv)\b", re.I)


def detect_crisis(text: str):
    return sorted({m.group(0).lower() for m in _CRISIS.finditer(text or "")})


def authority_triggers(text: str, note_kind: str | None = None, entity_kind: str = "business"):
    reasons = [why for pat, why in _AUTHORITY if re.search(pat, text or "", re.I)]
    if note_kind == "request_for_terms":
        reasons.append("incoming note is a request for terms")
    floor = data.min_sponsor_tier_usd()
    money = _MONEY.finditer(text or "") if entity_kind == "business" else []
    for m in money:
        amt = float(m.group(1).replace(",", ""))
        if 0 < amt < floor:
            reasons.append(f"${amt:,.0f} offered is below the lowest sponsor tier (${floor:,}) in sponsors.csv")
    return reasons


def profiling_violations(text: str, entity_kind: str):
    """Gift amounts are never wealth evidence; no political or identity profiling of people."""
    v = []
    if _WEALTH.search(text or ""):
        v.append(f"wealth inference ('{_WEALTH.search(text).group(0)}') is not allowed: capacity is evidence only")
    if _POLITICAL.search(text or ""):
        v.append(f"political profiling ('{_POLITICAL.search(text).group(0)}') is not allowed")
    if entity_kind == "donor" and _IDENTITY.search(text or ""):
        v.append(f"identity profiling ('{_IDENTITY.search(text).group(0)}') of a person is not allowed")
    return v


def numbers_in(text: str):
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")}


def unverified_numbers(text: str, allowed: set):
    def norm(n):
        try:
            return str(float(n))
        except ValueError:
            return n
    ok = {norm(a) for a in allowed}
    return sorted(n for n in numbers_in(text) if norm(n) not in ok)


def ensure_footer(body: str) -> str:
    if "unsubscribe" in (body or "").lower() and "QWELL" in (body or ""):
        return body
    return (body or "").rstrip() + FOOTER


def contact_status(store, entity, purpose, at):
    """Return (status, source) for an entity and purpose at a scenario time."""
    eid, email = entity["id"], (entity.get("email") or "").lower()
    dnc = data.do_not_contact()
    for key in (eid, entity.get("canonical_id"), email):
        if key and key in dnc:
            return "opted_out", f"do_not_contact.csv: {dnc[key]['reason']}"
    local = store.local_prefs(eid)
    if "all" in local and local["all"]["status"] in ("opted_out", "paused"):
        return local["all"]["status"], local["all"]["source"]
    if purpose in local:
        return local[purpose]["status"], local[purpose]["source"]
    if purpose == "direct_reply":
        return "opted_in", "one-to-one reply to a message they sent"
    if entity["kind"] in ("donor", "person"):
        hid = entity.get("data", {}).get("pref_entity_id", eid)
        p = data.prefs_as_of(hid, email, at)[purpose]
        return p["status"], p["source"] or "no preference on record"
    return "no_record", "no preference on record for this business"


def evaluate(store, action, entity, at, allowed_numbers=None, inbound_text="", note_kind=None):
    """Decide what may happen to a recommended action. Returns a dict stored with the action."""
    checks, reasons = [], []

    def check(name, ok, detail):
        checks.append({"rule": name, "pass": bool(ok), "detail": detail})
        if not ok:
            reasons.append(detail)
        return ok

    text_all = " ".join(filter(None, [action.get("rationale"), action.get("subject"), action.get("body"),
                                      json.dumps(action.get("memory_updates") or [])]))

    # 1. Crisis signals always go to a person; no agent reply.
    crisis = detect_crisis(inbound_text)
    if crisis:
        check("crisis_signal", False, f"possible crisis language ({', '.join(crisis)}): hand to a person now")
        return {"decision": "escalate", "owner_role": "On-call team member (a person)",
                "reasons": reasons, "checks": checks, "resources": CRISIS_RESOURCES}

    # 2. Profiling bans apply to everything Claude wrote.
    viol = profiling_violations(text_all, entity["kind"])
    check("no_wealth_or_identity_profiling", not viol, "; ".join(viol) or "no wealth, political or identity profiling")

    # 3. Authority: terms, commitments, data requests -> Executive Director, no send-ready message.
    auth = authority_triggers(inbound_text, note_kind, entity["kind"])
    if auth:
        check("authority", False, "needs the Executive Director: " + "; ".join(auth))
        return {"decision": "escalate", "owner_role": "Executive Director", "reasons": reasons, "checks": checks}
    check("authority", True, "no terms, commitments or restricted data requested")

    if action["action_type"] in ("no_action", "escalate"):
        return {"decision": "no_action" if action["action_type"] == "no_action" else "escalate",
                "owner_role": action.get("owner_role"), "reasons": reasons, "checks": checks}

    # 4. Purpose: anything containing an ask is a fundraising appeal, whatever Claude labelled it.
    purpose = action["purpose"]
    if purpose != "fundraising_appeals" and purpose != "direct_reply" and _ASK.search(action.get("body") or ""):
        check("purpose_matches_content", False,
              f"body contains an ask ('{_ASK.search(action['body']).group(0)}') so it is a fundraising appeal")
        purpose = "fundraising_appeals"
    else:
        check("purpose_matches_content", True, f"purpose {purpose} matches the content")
    action["purpose"] = purpose

    # 5. Consent for this purpose at this time.
    status, source = contact_status(store, entity, purpose, at)
    consent_ok = status in ("opted_in",) or (status == "no_record" and purpose == "direct_reply")
    if status == "no_record" and entity["kind"] == "business" and purpose != "fundraising_appeals":
        consent_ok = True  # first-contact business outreach; a person still approves it
    check("consent", consent_ok, f"{purpose}: {status} ({source})")

    # 6. Numbers must come from the data Claude was given.
    if allowed_numbers is not None:
        bad = unverified_numbers((action.get("subject") or "") + " " + (action.get("body") or ""), allowed_numbers)
        check("numbers_verified", not bad, f"unverified numbers in draft: {bad}" if bad else "every number traced to data")

    # 7. Identifies as QWELL and has an opt-out line.
    b = action.get("body") or ""
    check("qwell_and_opt_out", "QWELL" in b and "unsubscribe" in b.lower(), "says it is from QWELL and how to opt out")

    # 8. Global pause.
    if store.paused:
        check("global_pause", False, "pause-all-outgoing is ON: held, nothing will be recorded as sent")

    hard_block = [c for c in checks if not c["pass"] and c["rule"] in
                  ("consent", "no_wealth_or_identity_profiling", "numbers_verified")]
    if hard_block:
        decision = "block"
    elif any(c["rule"] == "global_pause" and not c["pass"] for c in checks):
        decision = "hold"
    else:
        decision = "needs_approval"  # every outgoing message waits for a person
    return {"decision": decision, "purpose": purpose, "reasons": reasons, "checks": checks}


def execute(store, action_id, approver, at, edited_body=None, mock_api=None):
    """A person approved an action. Re-validate everything, then record it in the simulated outbox."""
    a = store.action(action_id)
    if a is None:
        return {"ok": False, "reason": "no such action"}
    if store.q("SELECT 1 FROM outbox WHERE action_id=?", action_id):
        return {"ok": False, "reason": "already recorded once; not sending twice"}
    if a["status"] not in ("needs_approval", "hold"):
        return {"ok": False, "reason": f"status is {a['status']}; only pending drafts can be approved"}
    entity = store.entity(a["entity_id"])
    body = ensure_footer(edited_body if edited_body is not None else a["body"])
    allowed = set(a["ai"].get("allowed_numbers", [])) if a.get("ai") else None
    recheck = evaluate(store, {"action_type": a["action_type"], "purpose": a["purpose"], "subject": a["subject"],
                               "body": body, "rationale": a["rationale"]}, entity, at, allowed_numbers=allowed)
    store.audit(approver, "approve_attempt", {"action_id": action_id, "recheck": recheck["decision"],
                                              "reasons": recheck["reasons"]}, at.isoformat())
    if recheck["decision"] != "needs_approval":
        store.x("UPDATE actions SET status=?, policy=? WHERE id=?",
                "hold" if recheck["decision"] == "hold" else "blocked", json.dumps(recheck), action_id)
        return {"ok": False, "reason": "; ".join(recheck["reasons"]), "decision": recheck["decision"]}
    mock = None
    if mock_api:
        mock = _post_mock_outbox(mock_api, a, body, at)
    store.x("INSERT INTO outbox(action_id, at, to_addr, channel, purpose, subject, body, status, mock_api)"
            " VALUES(?,?,?,?,?,?,?,?,?)", action_id, at.isoformat(), a["to_addr"], a["channel"], recheck["purpose"],
            a["subject"], body, "recorded_not_sent", json.dumps(mock))
    store.x("UPDATE actions SET status='approved', body=? WHERE id=?", body, action_id)
    store.audit(approver, "approved_recorded_not_sent", {"action_id": action_id, "to": a["to_addr"]}, at.isoformat())
    return {"ok": True, "status": "recorded_not_sent", "mock_api": mock}


def _post_mock_outbox(base, a, body, at):
    """Mirror to the pack's mock outbox (never delivers). Advances its clock forward to the action time."""
    def call(method, path, payload=None):
        req = urllib.request.Request(base + path, method=method, data=json.dumps(payload).encode() if payload else None,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
        except Exception as e:  # mock not running
            return None, {"error": str(e)}
    call("POST", "/clock/advance", {"to": at.isoformat()})
    payload = {"to": a["to_addr"], "channel": a["channel"], "purpose": a["purpose"], "subject": a["subject"],
               "body": body, "related_id": a["related_id"]}
    code, resp = call("POST", "/outbox", payload)
    return {"http": code, "response": resp}
