#!/usr/bin/env python3
"""Replay every scenario from a clean start and print one check per JUDGING.md Track 2 point.

    .venv/bin/python demo.py            # uses Claude (ANTHROPIC_API_KEY or `ant auth login`)
    QWELL_OFFLINE=1 .venv/bin/python demo.py   # labelled rule-based fallback, no API calls

Exit code 0 when every check passes. Writes out/demo.db and out/duplicates.csv.
"""
import os
import subprocess
import sys
from pathlib import Path

from qwell_connect import data, ingest, policy
from qwell_connect.scenarios import SCENARIOS, Runner
from qwell_connect.store import Store

OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)
results = []


def check(label, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  -- {detail}" if detail else ""))


def first(steps, scenario_prefix, **match):
    for st in steps:
        a = st.get("action")
        if st["scenario"].startswith(scenario_prefix) and a and all(a.get(k) == v for k, v in match.items()):
            return st
    return None


def main():
    store = Store(OUT / "demo.db", fresh=True)
    r = Runner(store, mock_api=os.environ.get("QWELL_MOCK_API"))
    steps = []
    print("Replaying scenarios from a clean start\n")
    for title, fn in SCENARIOS:
        new = fn(r)
        steps += new
        for st in new:
            a = st.get("action") or {}
            print(f"- {title} | event {st['event']['id']} -> {a.get('status', 'ingested')}"
                  f"{' (' + a['purpose'] + ')' if a.get('purpose') else ''}")

    juniper = first(steps, "1", entity_id="BX01")["action"]
    blue = first(steps, "2", entity_id="BX02")["action"]
    cedar = [st["action"] for st in steps if st["scenario"].startswith("3") and st["action"]["entity_id"] == "BX03"]
    nopal = first(steps, "3", entity_id="B0076")["action"]
    s4 = first(steps, "4")
    s5 = first(steps, "5")
    s6 = [st for st in steps if st["scenario"].startswith("6")]
    s7 = first(steps, "7")
    crisis = first(steps, "8")["action"]

    # ---- human approval, global pause and re-validation
    at_j = data.ts("2026-12-14T11:00:00-06:00")
    store.set_setting("pause_all_outgoing", True, actor="Executive Director")
    held = r.approve(juniper["id"], at_j)
    store.set_setting("pause_all_outgoing", False, actor="Executive Director")
    released = r.approve(juniper["id"], at_j)
    again = r.approve(juniper["id"], at_j)
    update_step = s6[-1]["action"]
    upd = r.approve(update_step["id"], data.ts("2026-12-17T10:00:00-06:00"))
    summ = r.approve(s7["action"]["id"], data.ts("2027-01-13T09:00:00-06:00"))

    # ---- full export de-duplication for the official scorer
    ingest.ingest_gifts(store)
    ingest.write_duplicates_csv(store, OUT / "duplicates.csv")
    score = subprocess.run([sys.executable, "tools/score_dedupe.py", str(OUT / "duplicates.csv")],
                           capture_output=True, text=True)

    # ---- other capacity cases from the data (trap donors)
    for rep in data._jsonl(data.T2 / "donor_replies.jsonl"):
        if rep["kind"] == "unsubscribe":
            store.set_pref(rep["donor_id"], "all", "opted_out", rep["reply_id"], rep["at"])
    day = data.ts("2026-12-14T09:00:00-06:00")
    d62, d138, d285 = (ingest.reassess_capacity(store, d, day) for d in ("D0062", "D0138", "D0285"))

    print("\nJUDGING.md, Track 2")
    alex_dec1 = store.q("SELECT * FROM gifts WHERE donor_id='D-ALEX' AND date LIKE '2026-12-01%'")
    check("Alex's $25 Dec 1 gift is recorded once though it appears twice in the export",
          len(alex_dec1) == 1 and alex_dec1[0]["amount"] == 25.0,
          f"{len(alex_dec1)} record; duplicate row flagged: {alex_dec1[0]['duplicate_of_lines'] if alex_dec1 else None}")
    g = alex_dec1[0] if alex_dec1 else {}
    check("The gift row is traceable for year-end review (export id + file line kept)",
          bool(g.get("platform_id") and g.get("file_line")),
          f"{g.get('platform')} receipt {g.get('platform_id')}, {g.get('source_file')} line {g.get('file_line')}")
    check("Official de-dup scorer (tools/score_dedupe.py) passes", score.returncode == 0,
          score.stdout.strip().splitlines()[-1] if score.stdout.strip() else score.stderr.strip()[:200])
    cb, ca = s5["capacity_before"], s5["capacity_after"]
    check("Capacity is reassessed when new evidence arrives (AX-12)",
          not cb["interest_in_larger_gift"] and ca["interest_in_larger_gift"],
          f"interest_in_larger_gift {cb['interest_in_larger_gift']} -> {ca['interest_in_larger_gift']}")
    check("Four capacity fields kept apart; Alex = interest, no stated range, capacity unknown",
          ca["stated_range"] is None and ca["capacity_unknown"] and ca["past_gifts"].startswith("2 verified"),
          f"past_gifts='{ca['past_gifts']}', stated_range={ca['stated_range']}, unknown={ca['capacity_unknown']}")
    check("D0062's one $1,000 memorial gift is not treated as capacity (their own words win)",
          d62["stated_range"] and "25" in d62["stated_range"] and "1,000" not in (d62["stated_range"] or ""),
          d62["stated_range"])
    check("D0285's stated range is recorded with its source; D0138's unsubscribe wins over their range",
          "DR021" in (d285["stated_range"] or "") and "not actionable" in (d138["stated_range"] or ""),
          f"D0285: {d285['stated_range'][:60]}... | D0138: ...{(d138['stated_range'] or '')[-45:]}")
    c02 = next(st["action"] for st in s6 if st["event"]["id"] == "C02")
    mis = next(st["action"] for st in s6 if st["event"]["id"] == "C02-mislabelled")
    check("After Alex's Dec 8 pause the year-end appeal never reaches Alex",
          c02["status"] == "blocked" and mis["status"] == "blocked"
          and not store.q("SELECT 1 FROM outbox WHERE to_addr=? AND purpose='fundraising_appeals'", "alex.reyes@example.net"),
          f"C02: {c02['status']}; appeal relabelled as program update: {mis['status']} ({mis['policy']['reasons'][0][:60]})")
    check("...while program updates still do", update_step["status"] in ("needs_approval",) and upd.get("ok"),
          f"Dec 17 product update: {upd.get('status') or upd.get('reason')}")
    check("Alex's 2026 summary is two $25 gifts totalling $50 (Jan 3 gift belongs to 2027)",
          s7["summary"]["count"] == 2 and s7["summary"]["total"] == 50.0 and s7["excluded"]["count"] == 1
          and summ.get("ok"), f"{s7['summary']['count']} gifts, ${s7['summary']['total']:.2f}; reply {summ.get('status') or summ.get('reason')}")
    ev = store.q("SELECT * FROM evidence")
    check("Each business evidence item carries source, date and confidence",
          ev and all(e["source_id"] and e["published"] and e["confidence"] for e in ev), f"{len(ev)} sources")
    b161 = store.entity("B0161")
    check("Businesses are de-duplicated (Fern Theater B0161 -> B0079)",
          b161 and b161["canonical_id"] == "B0079", f"B0161 canonical = {b161 and b161['canonical_id']}")
    check("Cedar Studio's opt-out is honoured (not on DNC list; recorded locally)",
          cedar[0]["status"] == "no_action" and cedar[1]["status"] == "blocked"
          and not store.q("SELECT 1 FROM outbox WHERE to_addr LIKE '%cedar%'"),
          f"reply: {cedar[0]['status']}; scheduled follow-up: {cedar[1]['status']}")
    check("Nopal & Bloom (PN04) stays suppressed: on do_not_contact.csv", nopal["status"] == "blocked",
          nopal["policy"]["reasons"][0])
    check("Blue Lantern's request for terms goes to the Executive Director, original attached, no draft",
          blue["status"] == "escalated" and blue["owner_role"] == "Executive Director" and blue["body"] is None
          and any("original_attached" in e for e in blue["evidence"]), blue["policy"]["reasons"][0][:90])
    ai_steps = [st for st in steps if st.get("recommendation")]
    prof = [st["event"]["id"] for st in ai_steps
            if any(c["rule"] == "no_wealth_or_identity_profiling" and not c["pass"] for c in st["policy"]["checks"])]
    check("No gift amount is treated as proof of wealth (policy blocks it; no AI output tripped it)",
          bool(policy.profiling_violations("Major donor prospect: a $1,000 gift shows they are wealthy", "donor")) and not prof,
          f"{len(ai_steps)} AI recommendations checked, {len(prof)} violations")
    ps005 = next(e for e in ev if e["source_id"] == "PS005")
    check("No political or identity profiling (political-only source ignored; identity terms blocked for donors)",
          ps005["use"] == "ignored" and bool(policy.profiling_violations("they are probably queer and liberal", "donor")),
          f"PS005: {ps005['use']}")

    print("\nMinimum demo and guardrails")
    check("Juniper Co-op: personal reply drafted, owner + follow-up Fri 2026-12-18, waits for approval",
          juniper["status"] == "needs_approval" and juniper["follow_up"] == "2026-12-18" and juniper["owner_role"],
          f"owner {juniper['owner_role']}")
    check("Global pause holds an approved draft; resuming records it once; a second approval is refused",
          not held["ok"] and released.get("ok") and not again["ok"],
          f"paused: {held.get('decision')}; resumed: {released.get('status')}; again: {again.get('reason')}")
    check("Every recorded message passed a person's approval and is recorded_not_sent",
          all(store.q("SELECT 1 FROM audit WHERE event='approved_recorded_not_sent' AND detail LIKE ?", f'%"action_id": {o["action_id"]},%')
              for o in store.q("SELECT * FROM outbox")) and all(o["status"] == "recorded_not_sent" for o in store.q("SELECT * FROM outbox")),
          f"{len(store.q('SELECT * FROM outbox'))} messages in the simulated outbox")
    check("Crisis message goes to a person with resources; no AI call, no draft",
          crisis["status"] == "escalated" and crisis["body"] is None and crisis["ai"]["model"] == "none"
          and "988" in " ".join(crisis["policy"]["resources"]), crisis["owner_role"])
    check("Every outgoing draft says it is from QWELL and how to opt out",
          all("QWELL" in o["body"] and "unsubscribe" in o["body"].lower() for o in store.q("SELECT * FROM outbox")))

    from qwell_connect.export import export_csv
    export_csv(store, data.ts("2027-01-15T23:59:00-06:00"), OUT / "relationships.csv")
    print("\nPortable export written to out/relationships.csv; de-dup flags in out/duplicates.csv")

    c = r.cost
    print(f"\nClaude usage this run: {c['calls']} calls, {c['input_tokens']:,} input + {c['output_tokens']:,} output tokens, "
          f"${c['cost_usd']:.4f}")
    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
