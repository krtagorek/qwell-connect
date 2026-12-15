"""Deterministic ingestion: gift de-duplication and business evidence. No model involved."""
import csv
from datetime import datetime

from . import data

ALEX_EMAIL = "alex.reyes@example.net"


def _donor_ids():
    rows = data._csv(data.DATA / "fundraising" / "donors.csv")
    m = {r["email"].lower(): r["donor_id"] for r in rows if r.get("email")}
    m[ALEX_EMAIL] = "D-ALEX"
    return m


def ingest_gifts(store, as_of: datetime | None = None):
    """Load both exports. Each real gift is stored once, keeping its export row id and file line.

    Same-platform duplicates share an id; a cross-platform duplicate is the same donor email,
    day and amount on the other platform (each donor gives through one platform).
    Returns the list of duplicate rows flagged.
    """
    donors = _donor_ids()
    flagged = []
    seen = {}  # (email, day, amount) -> gift_key
    for platform, id_col, date_col, email_col, amt_col, ref_col in (
            ("actblue", "receipt_id", "date", "donor_email", "amount", "reference_code"),
            ("betterunite", "transaction_id", "created_at", "email", "amount_usd", "campaign_page")):
        for r in data.export_rows(platform):
            if as_of and data.ts(r[date_col]) > as_of:
                continue
            key = f"{platform}:{r[id_col]}"
            email = r[email_col].lower()
            sig = (email, r[date_col][:10], float(r[amt_col]))
            if store.q("SELECT 1 FROM duplicate_rows WHERE platform=? AND platform_id=? AND file_line=?",
                       platform, r[id_col], r["_file_line"]):
                continue  # flagged on an earlier run
            existing = store.q("SELECT * FROM gifts WHERE gift_key=?", key)
            if existing and existing[0]["file_line"] == r["_file_line"]:
                seen[sig] = key
                continue  # already ingested on an earlier run
            if existing or sig in seen:
                kept = key if existing else seen[sig]
                reason = ("same export id appears twice in the file" if existing
                          else f"same donor, day and amount already recorded as {kept}")
                store.x("INSERT OR IGNORE INTO duplicate_rows VALUES(?,?,?,?,?)",
                        platform, r[id_col], r["_file_line"], kept, reason)
                dup = store.q("SELECT duplicate_of_lines FROM gifts WHERE gift_key=?", kept)[0]["duplicate_of_lines"]
                lines = sorted(set(filter(None, (dup or "").split(";"))) | {f"{platform}:{r['_file_line']}"})
                store.x("UPDATE gifts SET duplicate_of_lines=? WHERE gift_key=?", ";".join(lines), kept)
                flagged.append({"platform": platform, "platform_id": r[id_col], "file_line": r["_file_line"],
                                "kept": kept, "reason": reason, "email": email})
                continue
            seen[sig] = key
            store.x("INSERT INTO gifts VALUES(?,?,?,?,?,?,?,?,?,?)", key, donors.get(email, f"unmatched:{email}"),
                    r[date_col], float(r[amt_col]), platform, r[id_col], r.get(ref_col), r["_file"],
                    r["_file_line"], None)
    if flagged:
        store.audit("system", "gift_dedupe", {"flagged": flagged})
    return flagged


def write_duplicates_csv(store, path):
    rows = store.q("SELECT platform, platform_id, file_line, kept_gift_key, reason FROM duplicate_rows ORDER BY platform, file_line")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["platform", "platform_id", "file_line", "kept_gift_key", "reason"])
        w.writeheader()
        w.writerows(rows)
    return rows


def gift_summary(store, donor_id, year):
    """Verified gifts for a donor in a calendar year, from de-duplicated records only."""
    gifts = store.q("SELECT * FROM gifts WHERE donor_id=? AND substr(date,1,4)=? ORDER BY date", donor_id, str(year))
    return {"year": year, "count": len(gifts), "total": round(sum(g["amount"] for g in gifts), 2),
            "gifts": [{"date": g["date"][:10], "amount": g["amount"], "platform": g["platform"],
                       "receipt": g["platform_id"], "reference": g["reference"],
                       "source_row": f"{g['source_file']}:{g['file_line']}",
                       "duplicate_rows_ignored": g["duplicate_of_lines"]} for g in gifts]}


def evidence_time(e):
    """When a piece of evidence became known: the exact time of the message it cites, if any."""
    import re
    m = re.search(r"\b(AX-\d+)\b", e["source"])
    if m and m.group(1) in data.alex_timeline():
        return data.ts(data.alex_timeline()[m.group(1)]["at"])
    m = re.search(r"\b(DR\d+)\b", e["source"])
    if m:
        for r in data._jsonl(data.T2 / "donor_replies.jsonl"):
            if r["reply_id"] == m.group(1):
                return data.ts(r["at"])
    return data.ts(e["date"])


def reassess_capacity(store, donor_id, as_of: datetime):
    """Four separate fields, rebuilt from evidence on every new item. Gift size is never wealth."""
    ev = [e for e in data.capacity_evidence() if e["donor_id"] == donor_id and evidence_time(e) <= as_of]
    ev += [{"evidence_type": f["field"], "detail": f["value"], "date": f["date"], "source": f["source"]}
           for f in store.facts(donor_id) if f["field"] in ("stated_range", "expressed_interest", "unsubscribe")]
    gifts = store.q("SELECT amount, date FROM gifts WHERE donor_id=? AND date<=?", donor_id, as_of.isoformat())
    past = (f"{len(gifts)} verified gift(s), ${sum(g['amount'] for g in gifts):,.2f} in all (de-duplicated exports)"
            if gifts else next((e["detail"] for e in ev if e["evidence_type"] == "past_gifts"), None))
    ranges = [e for e in ev if e["evidence_type"] == "stated_range"]
    interest = [e for e in ev if e["evidence_type"] == "expressed_interest"]
    stated = f"{ranges[-1]['detail']} (source {ranges[-1]['source']}, {ranges[-1]['date']})" if ranges else None
    unsub = store.local_prefs(donor_id).get("all")
    if unsub and unsub["status"] == "opted_out":
        stated = (stated + " -- not actionable: donor unsubscribed") if stated else None
    rec = {"donor_id": donor_id,
           "past_gifts": past,
           "stated_range": stated,
           "interest_in_larger_gift": bool(interest) and not ranges,
           "capacity_unknown": not ranges,
           "evidence": [{k: e[k] for k in ("evidence_type", "detail", "date", "source")} for e in ev],
           "note": "Past gifts describe history only; they are not evidence of wealth or capacity."}
    store.x("INSERT OR REPLACE INTO capacity VALUES(?,?,?,?,?,?,?)", donor_id, rec["past_gifts"], rec["stated_range"],
            int(rec["interest_in_larger_gift"]), int(rec["capacity_unknown"]),
            __import__("json").dumps(rec["evidence"]), as_of.isoformat())
    store.audit("system", "capacity_reassessed", rec, as_of.isoformat())
    return rec


def _canonical_business(bid):
    """De-duplicate businesses that share a website and street address (lowest id wins)."""
    bs = data.businesses()
    b = bs.get(bid)
    if not b:
        return bid
    twins = sorted(x["business_id"] for x in bs.values()
                   if x["website"] == b["website"] and x["street_address"] == b["street_address"])
    return twins[0]


def ingest_business_evidence(store, as_of: datetime):
    """Each source keeps source id, date, confidence, decision-maker role and contact route.

    Never reads self-identified owner tags: evidence is what a business did in public, not who owns it.
    """
    out = []
    for s in data.public_sources():
        bid = s["business_id"]
        canon = _canonical_business(bid)
        b = data.businesses().get(bid) or data.prospects_extra().get(bid, {})
        name = b.get("name", bid)
        age_days = (as_of - data.ts(s["published"])).days
        status_local = store.local_prefs(bid).get("all")
        if s["signal"] == "political_only":
            use, why = "ignored", "a political contribution is not evidence of community support; a 501(c)(3) never sorts prospects by politics"
        elif bid in data.do_not_contact() or canon in data.do_not_contact():
            use, why = "suppressed", "business is on do_not_contact.csv"
        elif status_local and status_local["status"] == "opted_out":
            use, why = "suppressed", f"business opted out ({status_local['source']})"
        elif "permanently closed" in b.get("public_signals", "") or "closed" in b.get("notes", "").lower():
            use, why = "excluded", "business listing says it is closed"
        elif age_days > 730:
            use, why = "stale", f"evidence is {age_days // 365} years old"
        elif s["confidence"] == "low":
            use, why = "weak", "low-confidence signal (" + s["notes"][:80] + ")"
        else:
            use, why = "counted", s["notes"][:120]
        if canon != bid:
            why += f" | same business as {canon} (matching website and address): merged"
        store.x("INSERT OR REPLACE INTO evidence VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", s["source_id"], bid, canon,
                s["source_type"], s["title"], s["published"], s["decision_maker_role"], s["contact_route"],
                s["signal"], s["confidence"], use, why)
        store.upsert_entity(canon, "business", name if canon == bid else data.businesses()[canon]["name"],
                            email=s["contact_route"] if "@" in s["contact_route"] else None, canonical_id=canon)
        if canon != bid:
            store.upsert_entity(bid, "business", name, canonical_id=canon, stage="merged_duplicate")
        out.append(s["source_id"])
    store.audit("system", "business_evidence_ingested", {"sources": len(out)}, as_of.isoformat())
    return out
