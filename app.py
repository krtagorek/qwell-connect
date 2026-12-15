"""QWELL Connect: one-page scenario replay and approval center.

    .venv/bin/streamlit run app.py
"""
import json
import os

import streamlit as st

from qwell_connect import data
from qwell_connect.scenarios import SCENARIOS, Runner
from qwell_connect.store import Store

st.set_page_config(page_title="QWELL Connect", layout="wide")
PURPLE = "#6B3FA0"

if "store" not in st.session_state:
    st.session_state.store = Store(":memory:")
    st.session_state.runner = Runner(st.session_state.store, mock_api=os.environ.get("QWELL_MOCK_API"))
    st.session_state.steps = []
    st.session_state.done = 0
store: Store = st.session_state.store
runner: Runner = st.session_state.runner

STATUS_BADGE = {"needs_approval": "🟡 Waiting for a person", "escalated": "🟠 Escalated", "blocked": "⛔ Blocked by policy",
                "no_action": "⚪ No action (suppressed)", "hold": "⏸ Held: pause is on", "approved": "✅ Approved, recorded (not sent)",
                "rejected": "✖ Rejected"}

# ------------------------------------------------------------------ header and controls
st.markdown(f"<h1 style='color:{PURPLE};margin-bottom:0'>QWELL Connect</h1>"
            "<p style='margin-top:0'>Relationship manager for QWELL's Executive Director. Claude recommends; "
            "fixed rules decide; a person approves. All data is synthetic and nothing is ever sent.</p>",
            unsafe_allow_html=True)

c1, c2, c3, c4 = st.columns([2, 1, 1, 2])
with c1:
    if st.session_state.done < len(SCENARIOS):
        title, fn = SCENARIOS[st.session_state.done]
        if st.button(f"▶ Replay next: {title}", type="primary"):
            with st.spinner("Event in → memory → Claude → policy …"):
                st.session_state.steps += fn(runner)
            st.session_state.done += 1
            st.rerun()
    else:
        st.success("All scenarios replayed.")
with c2:
    if st.button("▶▶ Replay all"):
        with st.spinner("Replaying every scenario …"):
            while st.session_state.done < len(SCENARIOS):
                st.session_state.steps += SCENARIOS[st.session_state.done][1](runner)
                st.session_state.done += 1
        st.rerun()
with c3:
    if st.button("↺ Reset"):
        for k in ("store", "runner", "steps", "done"):
            st.session_state.pop(k, None)
        st.rerun()
with c4:
    paused = st.toggle("⏸ Pause all outgoing", value=store.paused,
                       help="Stops every outgoing action. Drafts stay in the queue; nothing is recorded twice on resume.")
    if paused != store.paused:
        store.set_setting("pause_all_outgoing", paused, actor="Executive Director")
        st.rerun()

# ------------------------------------------------------------------ dashboard tiles
acts = store.actions()
count = lambda s: sum(a["status"] == s for a in acts)
m = st.columns(6)
m[0].metric("Relationships", len(store.q("SELECT id FROM entities WHERE canonical_id=id")))
m[1].metric("Waiting for approval", count("needs_approval") + count("hold"))
m[2].metric("Escalated", count("escalated"))
m[3].metric("Blocked by policy", count("blocked") + count("no_action"))
m[4].metric("Verified gifts (de-duplicated)", len(store.q("SELECT 1 FROM gifts")),
            delta=f"{len(store.q('SELECT 1 FROM duplicate_rows'))} duplicate rows ignored", delta_color="off")
c = runner.cost
m[5].metric("Claude cost this session", f"${c['cost_usd']:.3f}", delta=f"{c['calls']} calls", delta_color="off")

tab_replay, tab_queue, tab_people, tab_evidence, tab_audit = st.tabs(
    ["Scenario replay", "Approval center", "Relationship memory", "Business evidence", "Audit trail"])

# ------------------------------------------------------------------ replay
with tab_replay:
    if not st.session_state.steps:
        st.info("Press **Replay next** to play the first event. Each step shows the incoming event, the updated memory, "
                "Claude's recommendation, the policy decision and the resulting action.")
    for st_ in reversed(st.session_state.steps):
        a = st_.get("action") or {}
        with st.container(border=True):
            st.markdown(f"#### {st_['scenario']} · `{st_['event']['id']}` · {st_['at'][:16].replace('T', ' ')}  "
                        f"&nbsp; **{STATUS_BADGE.get(a.get('status'), 'ingested')}**")
            l, mid, rt = st.columns(3)
            with l:
                st.caption("1 · INCOMING EVENT")
                st.write(st_["event"]["text"][:800])
                if st_.get("dedupe"):
                    st.caption("De-duplication")
                    st.json(st_["dedupe"], expanded=False)
                if st_.get("summary"):
                    st.caption("Verified 2026 gifts (from de-duplicated records)")
                    st.json(st_["summary"], expanded=False)
            with mid:
                st.caption("2 · CLAUDE'S RECOMMENDATION")
                rec = st_.get("recommendation")
                if rec:
                    st.markdown(f"**{rec['action_type']}** · purpose `{rec['purpose']}` · owner *{rec['owner_role']}*")
                    st.write(rec["rationale"])
                    for q in rec["evidence_quotes"]:
                        st.markdown(f"> “{q}”")
                    if a.get("ai", {}).get("follow_up_override"):
                        st.caption("Date corrected by rules: " + a["ai"]["follow_up_override"])
                else:
                    st.write("No AI used for this step (scheduled sequence, campaign merge, data ingestion or crisis rule).")
                if st_.get("capacity_after"):
                    st.caption("Capacity reassessed (four separate fields)")
                    b, af = st_["capacity_before"], st_["capacity_after"]
                    st.table({k: [str(b[k]), str(af[k])] for k in ("past_gifts", "stated_range", "interest_in_larger_gift", "capacity_unknown")})
            with rt:
                st.caption("3 · POLICY DECISION AND ACTION")
                pol = st_.get("policy")
                if pol:
                    for chk in pol["checks"]:
                        st.markdown(("✅ " if chk["pass"] else "❌ ") + f"`{chk['rule']}` {chk['detail']}")
                    if pol.get("resources"):
                        st.error("Hand to a person now. Resources to share:\n\n" + "\n".join(f"- {x}" for x in pol["resources"]))
                if a.get("body"):
                    st.text_area("Draft", a["body"], height=180, key=f"pv{a['id']}", disabled=True)
                if st_.get("evidence"):
                    st.dataframe([{k: e[k] for k in ("source_id", "canonical_id", "published", "confidence", "signal", "use", "reason")}
                                  for e in st_["evidence"]], hide_index=True)

# ------------------------------------------------------------------ approval center
with tab_queue:
    pending = [a for a in acts if a["status"] in ("needs_approval", "hold")]
    st.subheader(f"Waiting for a person ({len(pending)})")
    for a in pending:
        with st.container(border=True):
            ent = store.entity(a["entity_id"])
            st.markdown(f"**{ent['name']}** · {a['action_type']} · `{a['purpose']}` · to `{a['to_addr']}` · "
                        f"owner *{a['owner_role']}* · follow up **{a['follow_up'] or '—'}**")
            st.caption("Why: " + (a["rationale"] or ""))
            if (a.get("ai") or {}).get("claude_flagged_for_review"):
                st.warning("Claude flagged this for a closer look: " + a["ai"]["claude_flagged_for_review"])
            subj = st.text_input("Subject", a["subject"] or "", key=f"s{a['id']}")
            body = st.text_area("Message (edit before approving)", a["body"] or "", height=220, key=f"b{a['id']}")
            at = data.ts(a["at"])
            b1, b2, _ = st.columns([1, 1, 4])
            if b1.button("Approve → simulated outbox", key=f"ap{a['id']}", type="primary"):
                if subj != (a["subject"] or ""):
                    store.x("UPDATE actions SET subject=? WHERE id=?", subj, a["id"])
                res = runner.approve(a["id"], at, edited_body=body)
                (st.success if res["ok"] else st.error)(res.get("status") or res.get("reason"))
                st.rerun()
            if b2.button("Reject", key=f"rj{a['id']}"):
                store.x("UPDATE actions SET status='rejected' WHERE id=?", a["id"])
                store.audit("Executive Director", "rejected", {"action_id": a["id"]}, a["at"])
                st.rerun()
    st.subheader("Escalated to a person")
    for a in [a for a in acts if a["status"] == "escalated"]:
        with st.expander(f"{store.entity(a['entity_id'])['name']} → {a['owner_role']}: {', '.join(a['policy']['reasons'])[:120]}"):
            st.write(a["rationale"])
            for e in a["evidence"]:
                st.markdown(f"> {e.get('original_attached') or e.get('quote')}  \n— `{e['source']}`")
    st.subheader("Blocked or suppressed")
    st.dataframe([{"who": store.entity(a["entity_id"])["name"], "what": a["action_type"], "purpose": a["purpose"],
                   "status": a["status"], "why": "; ".join(a["policy"]["reasons"]) or a["rationale"]}
                  for a in acts if a["status"] in ("blocked", "no_action")], hide_index=True)
    st.subheader("Simulated outbox (recorded_not_sent)")
    st.dataframe(store.q("SELECT at, to_addr, purpose, subject, status FROM outbox"), hide_index=True)

# ------------------------------------------------------------------ memory
with tab_people:
    ents = store.q("SELECT id, name FROM entities WHERE canonical_id=id ORDER BY kind, name")
    people = [e for e in ents if store.facts(e["id"]) or store.q("SELECT 1 FROM gifts WHERE donor_id=?", e["id"])]
    if people:
        pick = st.selectbox("Relationship", [f"{e['name']} ({e['id']})" for e in people])
        eid = pick.split("(")[-1].rstrip(")")
        mem = runner.memory(eid, data.ts("2027-01-15T23:59:00-06:00"))
        cols = st.columns(2)
        cols[0].markdown("**Contact permissions** (as of now)")
        cols[0].json(mem["contact_permissions"])
        if mem.get("capacity"):
            cols[1].markdown("**Capacity (evidence only)**")
            cols[1].json(mem["capacity"])
        if mem.get("gifts"):
            st.markdown("**Verified gifts** (each traceable to its export row)")
            st.dataframe(mem["gifts"], hide_index=True)
        st.markdown("**Timeline** · *verified* = from a record · *interpretation* = Claude's reading, with the quote")
        st.dataframe([{k: f[k] for k in ("date", "kind", "field", "value", "quote", "source")} for f in store.facts(eid)],
                     hide_index=True)
        st.markdown("**Decisions**")
        st.dataframe([{"at": a["at"][:16], "action": a["action_type"], "purpose": a["purpose"], "status": a["status"],
                       "owner": a["owner_role"], "follow_up": a["follow_up"]} for a in acts if a["entity_id"] == eid],
                     hide_index=True)

    from qwell_connect.export import export_csv
    st.download_button("⬇ Export relationships (CSV)", export_csv(store, data.ts("2027-01-15T23:59:00-06:00")),
                       file_name="qwell_relationships.csv", mime="text/csv")

with tab_evidence:
    st.dataframe(store.q("SELECT source_id, business_id, canonical_id, source_type, published, decision_maker_role, "
                         "contact_route, signal, confidence, use, reason FROM evidence ORDER BY use, source_id"),
                 hide_index=True)

with tab_audit:
    st.dataframe([{**r, "detail": r["detail"][:300]} for r in store.q("SELECT scenario_at, actor, event, detail FROM audit ORDER BY id DESC")],
                 hide_index=True)
