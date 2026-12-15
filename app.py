"""QWELL Connect: scenario replay and approval center for QWELL's Executive Director.

    .venv/bin/streamlit run app.py

Claude recommends, the policy engine checks, a person approves. Synthetic data only; the outbox is
simulated and nothing is ever sent.
"""
import os

import streamlit as st

from qwell_connect import data, policy
from qwell_connect import presentation as ui
from qwell_connect.export import export_csv
from qwell_connect.scenarios import SCENARIOS, Runner
from qwell_connect.store import Store

st.set_page_config(page_title="QWELL Connect", page_icon=":material/handshake:", layout="wide")

NAV = ["Replay", "Approval center", "Relationships", "Business evidence", "Audit trail"]
QUEUES = ["review", "escalated", "blocked", "outbox"]
QUEUE_LABEL = {"review": "Needs review", "escalated": "Escalated", "blocked": "Blocked or suppressed",
               "outbox": "Simulated outbox"}
END_OF_DEMO = data.ts("2027-01-15T23:59:00-06:00")

# ---------------------------------------------------------------- scoped styling
st.html("""<style>
:root { --qc-purple:#5B2A86; --qc-ink:#24212B; --qc-muted:rgba(36,33,43,.72); --qc-line:#E6E0D9; }
.block-container { padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1280px; }
.qc-title { font-size: 1.75rem; font-weight: 800; color: var(--qc-purple); line-height: 1.15; margin: 0; }
.qc-tag { color: var(--qc-muted); font-size: .95rem; margin: .1rem 0 0 0; }
.qc-kicker { font-size: .78rem; font-weight: 700; letter-spacing: .06em; text-transform: uppercase;
             color: var(--qc-muted); margin: 0 0 .25rem 0; }
.qc-headline { font-size: 1.2rem; font-weight: 800; line-height: 1.35; margin: .15rem 0 .35rem 0; }
.qc-quote { border-left: 4px solid var(--qc-purple); background: #F5F1EC; padding: .55rem .8rem;
            border-radius: 0 8px 8px 0; margin: .3rem 0 .5rem 0; font-size: .98rem; }
.qc-msg { background: #FAF8F5; border: 1px solid var(--qc-line); border-radius: 8px; padding: .6rem .8rem;
          white-space: pre-wrap; font-size: .95rem; overflow-wrap: anywhere; }
.qc-previous { opacity: .62; }
/* long rule ids and reasons wrap instead of breaking the layout */
code { white-space: pre-wrap !important; overflow-wrap: anywhere; word-break: break-word; }
[data-testid="stMarkdownContainer"] p, [data-testid="stCaptionContainer"] { overflow-wrap: anywhere; }
/* metric labels and button labels may wrap rather than clip */
[data-testid="stMetricLabel"] p, [data-testid="stMetricLabel"] div { white-space: normal !important; overflow: visible !important; }
.stButton button p, .stDownloadButton button p { white-space: normal; text-align: center; }
[data-testid="stMetricValue"] { font-size: 1.7rem; }
</style>""")

# ---------------------------------------------------------------- session
def fresh_session():
    st.session_state.store = Store(":memory:")
    st.session_state.runner = Runner(st.session_state.store, mock_api=os.environ.get("QWELL_MOCK_API"))
    st.session_state.runs = []      # [{"idx", "title", "steps"}], oldest first
    st.session_state.steps = []     # flat list, kept for compatibility
    st.session_state.done = 0
    st.session_state.running = None  # None | int index | "all"
    st.session_state.flash = None
    st.session_state.nav = "Replay"
    st.session_state.queue = "review"
    st.session_state.focus = None
    st.session_state.trace = None
    st.session_state.pause_toggle = False


if "store" not in st.session_state:
    fresh_session()
store: Store = st.session_state.store
runner: Runner = st.session_state.runner


def goto(view, queue=None, focus=None, trace=None, rel=None):
    st.session_state.nav = view
    if queue:
        st.session_state.queue = queue
    if focus is not None:
        st.session_state.focus = focus
    if trace is not None:
        st.session_state.trace = trace
    if rel is not None:
        st.session_state.rel = rel


def start_run(mode):
    st.session_state.running = mode
    st.session_state.nav = "Replay"


def reset_demo():
    fresh_session()


def set_pause():
    store.set_setting("pause_all_outgoing", st.session_state.pause_toggle, actor="Executive Director")


def queue_of(a):
    return {"needs_approval": "review", "hold": "review", "escalated": "escalated", "blocked": "blocked",
            "no_action": "blocked", "approved": "outbox"}.get(a["status"])


acts = store.actions()
by_queue = {q: [a for a in acts if queue_of(a) == q] for q in QUEUES}
event_for = {st_["action"]["id"]: st_["event"] for st_ in st.session_state.steps if st_.get("action")}
name_of = lambda eid: (store.entity(eid) or {}).get("name", eid)
running = st.session_state.running

# ---------------------------------------------------------------- header
head_l, head_r = st.columns([3, 2], vertical_alignment="center")
with head_l:
    st.html("<p class='qc-title'>QWELL Connect</p>"
            "<p class='qc-tag'>Relationship manager for QWELL's Executive Director. "
            "<b>Claude recommends · Policy checks · A person approves.</b></p>")
    st.badge("Synthetic demo · Nothing is sent", icon=":material/science:", color="gray")
with head_r:
    with st.container(border=True):
        if store.paused:
            st.badge("Outgoing messages PAUSED", icon=":material/pause_circle:", color="yellow")
        else:
            st.badge("Outgoing messages active", icon=":material/check_circle:", color="green")
        st.toggle("Pause all outgoing", key="pause_toggle", on_change=set_pause,
                  disabled=running is not None,
                  help="Holds every outgoing message. Drafts stay in the queue. On resume each approval is "
                       "re-checked and recorded once.")

counts = st.container(horizontal=True, gap="small")
for lbl, q in (("Needs review", "review"), ("Escalated", "escalated"), ("Blocked or suppressed", "blocked"),
               ("In simulated outbox", "outbox")):
    counts.metric(lbl, len(by_queue[q]), border=True, width="stretch")

st.segmented_control(
    "View", NAV, key="nav", required=True, label_visibility="collapsed", width="stretch",
    format_func=lambda v: f"Approval center · {len(by_queue['review']) + len(by_queue['escalated'])}"
    if v == "Approval center" else v, disabled=running is not None)
nav = st.session_state.nav


# ---------------------------------------------------------------- shared renderers
def outcome_header(a, step, prominent=True, label=None):
    o = ui.outcome(a, name_of(a["entity_id"]) if a else "")
    row = st.container(horizontal=True, vertical_alignment="center", gap="small")
    if label:
        row.badge(label, color="gray")
    row.badge(o["label"], icon=o["icon"], color=o["color"])
    if o["rule"]:
        row.badge(o["rule"], icon=":material/gavel:", color="gray")
    row.caption(f"{ui.display_title(step['scenario'])} · `{step['event']['id']}` · {ui.fmt_time(step['at'])}")
    st.html(f"<p class='qc-headline'>{o['headline']}</p>" if prominent
            else f"<p style='font-weight:700;margin:.1rem 0'>{o['headline']}</p>")
    owner_line = f"**Next step:** {o['owner']}"
    if a and a.get("follow_up") and a["status"] not in ("blocked", "no_action"):
        owner_line += f" · **Follow-up:** {ui.fmt_date(a['follow_up'])}"
    st.markdown(owner_line)
    if o["reason"]:
        st.markdown(f"**Why:** {o['reason']}" + "".join(f"\n- {pt}" for pt in o["points"]))
    return o


def staff_tasks(a, event_text):
    for t in ui.staff_followups(a, event_text):
        st.warning(f"**Staff follow-up: {t['task']}**  \nOwner: {t['owner']} · Due: {ui.fmt_date(t['due'])} · "
                   f"Source: `{t['source']}`  \n{t['note']}", icon=":material/assignment:")


def route_buttons(a, key):
    row = st.container(horizontal=True, gap="small")
    q = queue_of(a)
    if q:
        row.button(f"Open in {QUEUE_LABEL[q]}", key=f"go{key}", icon=":material/arrow_forward:",
                   on_click=goto, args=("Approval center",), kwargs={"queue": q, "focus": a["id"]},
                   disabled=running is not None)
    row.button("Trace in audit trail", key=f"tr{key}", icon=":material/timeline:", type="tertiary",
               on_click=goto, args=("Audit trail",), kwargs={"trace": a["id"]}, disabled=running is not None)


def policy_checklist(pol):
    if not pol:
        return
    checks = pol.get("checks", [])
    passed = sum(c["pass"] for c in checks)
    with st.expander(f"Policy checklist · {passed} of {len(checks)} passed", icon=":material/fact_check:"):
        for c in checks:
            mark = "Pass" if c["pass"] else "Fail"
            st.markdown(f"{'✅' if c['pass'] else '❌'} **{mark} · {ui.RULE_LABEL.get(c['rule'], c['rule'])}** "
                        f"(`{c['rule']}`)  \n{c['detail']}")


def result_card(step, prominent=True, label=None, key=""):
    a = step.get("action")
    with st.container(border=True):
        if not a:  # data ingestion step (business evidence)
            row = st.container(horizontal=True, vertical_alignment="center", gap="small")
            if label:
                row.badge(label, color="gray")
            row.badge("Records updated", icon=":material/database:", color="blue")
            rows = step.get("evidence") or []
            uses = {}
            for e in rows:
                uses[e["use"]] = uses.get(e["use"], 0) + 1
            st.html(f"<p class='qc-headline'>{len(rows)} public sources reviewed and saved with source, date and confidence</p>")
            st.markdown(" · ".join(f"**{k}:** {v}" for k, v in sorted(uses.items())))
            if prominent:
                st.button("Open business evidence", key=f"ev{key}", on_click=goto, args=("Business evidence",))
            return
        o = outcome_header(a, step, prominent, label)
        if not prominent:
            route_buttons(a, key)
            return
        pol = a.get("policy") or {}
        if pol.get("resources"):
            st.error("**Hand to a person now. Do not reply with AI.** Resources to share:\n\n"
                     + "\n".join(f"- {r}" for r in pol["resources"]), icon=":material/emergency:")
        if o["rule_id"] == "authority":
            phrases = ui.trigger_phrases(step["event"]["text"])
            if phrases:
                st.markdown("**Triggered by:** " + " · ".join(f"“{p}”" for p in phrases))
        staff_tasks(a, step["event"]["text"])

        left, right = st.columns(2, gap="medium")
        with left:
            ev = step["event"]
            who = ev.get("from_role") or ev.get("kind_hint") or ""
            st.html(f"<p class='qc-kicker'>Incoming message{(' · from ' + _esc(who)) if who else ''}</p>")
            st.html(f"<div class='qc-msg'>{_esc(ev['text'][:900])}</div>")
            quotes = [e.get("quote") for e in a.get("evidence") or [] if e.get("quote")]
            if quotes:
                st.html("<p class='qc-kicker' style='margin-top:.8rem'>Exact supporting quote</p>")
                for q in quotes[:3]:
                    st.html(f"<div class='qc-quote'>“{_esc(q)}”</div>")
        with right:
            rec = step.get("recommendation")
            st.html("<p class='qc-kicker'>Claude's recommendation</p>")
            if rec:
                st.markdown(f"**{ui.ACTION_LABEL.get(rec['action_type'], rec['action_type'])}** · "
                            f"{ui.PURPOSE_LABEL.get(rec['purpose'], rec['purpose'])} · owner: {rec['owner_role']}")
                st.write(rec["rationale"])
                if (a.get("ai") or {}).get("next_step"):
                    st.caption("Suggested next step: " + a["ai"]["next_step"])
                if (a.get("ai") or {}).get("follow_up_override"):
                    st.caption("Follow-up date set by the rules from the message: " + a["ai"]["follow_up_override"])
            else:
                st.write("No AI was used for this step. It came from a scheduled sequence, a campaign merge or "
                         "the crisis rule, and went straight to the policy check.")
            if a.get("body"):
                st.html("<p class='qc-kicker' style='margin-top:.8rem'>Draft (edit it in the approval center)</p>")
                if a.get("subject"):
                    st.markdown(f"**Subject:** {a['subject']}")
                st.html(f"<div class='qc-msg'>{_esc(a['body'])}</div>")
        route_buttons(a, key)
        policy_checklist(pol)
        details = {k: step[k] for k in ("dedupe", "summary", "excluded") if step.get(k)}
        if step.get("capacity_after") or details or a.get("ai"):
            with st.expander("Supporting records", icon=":material/description:"):
                if step.get("capacity_after"):
                    b, af = step["capacity_before"], step["capacity_after"]
                    st.markdown("**Capacity reassessed** (four separate fields; a gift amount is never wealth)")
                    st.table({"Field": ["Past gifts", "Stated range", "Interest in a larger gift", "Capacity unknown"],
                              "Before": [str(b[k]) for k in ("past_gifts", "stated_range", "interest_in_larger_gift", "capacity_unknown")],
                              "After": [str(af[k]) for k in ("past_gifts", "stated_range", "interest_in_larger_gift", "capacity_unknown")]})
                for k, v in details.items():
                    st.markdown(f"**{ {'dedupe': 'De-duplication', 'summary': 'Verified gifts this year', 'excluded': 'Gifts outside the year'}[k] }**")
                    st.json(v, expanded=False)
                ai = a.get("ai") or {}
                if ai.get("model") and ai.get("model") != "none":
                    st.caption(f"Model: {ai.get('model')} · {ai.get('input_tokens', 0):,} input / "
                               f"{ai.get('output_tokens', 0):,} output tokens · ${ai.get('cost_usd', 0):.4f}")


def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------- Replay view
run_status = None
if nav == "Replay":
    total = len(SCENARIOS)
    done = st.session_state.done
    with st.container(border=True):
        c_main, c_side = st.columns([3, 2], vertical_alignment="center")
        with c_main:
            if running is not None:
                idx = done
                st.html(f"<p class='qc-kicker'>Now running · {idx + 1} of {total}</p>"
                        f"<p class='qc-headline'>{ui.display_title(SCENARIOS[idx][0])}</p>")
            elif done < total:
                st.html(f"<p class='qc-kicker'>Next · {done + 1} of {total}</p>"
                        f"<p class='qc-headline'>{ui.display_title(SCENARIOS[done][0])}</p>")
            else:
                st.html(f"<p class='qc-kicker'>Done · {total} of {total}</p>"
                        "<p class='qc-headline'>Every scenario has been replayed</p>")
            st.progress(done / total)
        with c_side:
            st.button("Run next scenario", type="primary", icon=":material/play_arrow:", width="stretch",
                      on_click=start_run, args=(done,), disabled=running is not None or done >= total)
            sec = st.container(horizontal=True, gap="small")
            sec.button("Replay all", icon=":material/fast_forward:", on_click=start_run, args=("all",),
                       disabled=running is not None or done >= total)
            sec.button("Reset demo", icon=":material/restart_alt:", on_click=reset_demo, disabled=running is not None)
    fl = st.session_state.flash
    if fl and fl["kind"] == "error" and fl["action_id"] is None and running is None:
        st.error(fl["msg"], icon=":material/error:")
    if running is not None:
        run_status = st.status(f"Running {done + 1} of {total} · {ui.display_title(SCENARIOS[done][0])}: "
                               "reading the event, asking Claude, checking policy…", state="running")

    runs = st.session_state.runs
    if not runs and running is None:
        st.info("Press **Run next scenario**. Each result leads with the decision: what happens, who owns the next "
                "step, and the rule or evidence that decided it. Scenario 1 is a routine request and scenario 2 needs "
                "the Executive Director.", icon=":material/touch_app:")
    for i, run in enumerate(reversed(runs)):
        latest = i == 0
        if latest:
            st.html(f"<p class='qc-kicker' style='margin-top:.6rem'>"
                    f"{'Previous result (a new scenario is running)' if running is not None else 'Latest result'}"
                    f" · {run['idx'] + 1} of {total}</p>")
        elif i == 1:
            st.html("<p class='qc-kicker' style='margin-top:1rem'>Earlier results · newest first</p>")
        wrap = st.container()
        for j, step in enumerate(run["steps"]):
            with wrap:
                if latest and running is None:
                    result_card(step, prominent=True, key=f"{run['idx']}-{j}")
                else:
                    result_card(step, prominent=False, key=f"{run['idx']}-{j}",
                                label="Previous result" if latest else f"Scenario {run['idx'] + 1}")

# ---------------------------------------------------------------- Approval center
elif nav == "Approval center":
    flash = st.session_state.flash
    open_ids = [a["id"] for a in by_queue["review"]] if st.session_state.queue == "review" else []
    if flash and flash.get("action_id") in open_ids and flash["kind"] != "ok":
        pass  # shown next to the Approve button instead
    elif flash:
        (st.success if flash["kind"] == "ok" else st.warning if flash["kind"] == "hold" else st.error)(
            flash["msg"], icon=":material/info:")
        if flash["kind"] == "ok":
            st.button("View it in the simulated outbox", icon=":material/outbox:", on_click=goto,
                      args=("Approval center",), kwargs={"queue": "outbox", "focus": flash["action_id"]})
    st.segmented_control("Queue", QUEUES, key="queue", required=True, label_visibility="collapsed",
                         format_func=lambda q: f"{QUEUE_LABEL[q]} · {len(by_queue[q])}", width="stretch")
    q = st.session_state.queue
    items = by_queue[q]
    if not items:
        st.info({"review": "Nothing is waiting for review. Run a scenario on the Replay view.",
                 "escalated": "Nothing is escalated.", "blocked": "Nothing has been blocked or suppressed.",
                 "outbox": "The simulated outbox is empty. Approved drafts are recorded here and never sent."}[q])

    if q == "review" and items:
        ids = [a["id"] for a in items]
        focus = st.session_state.focus if st.session_state.focus in ids else ids[0]
        for a in items:
            o = ui.outcome(a, name_of(a["entity_id"]))
            ev = event_for.get(a["id"], {})
            with st.container(border=True):
                c1, c2 = st.columns([3, 1], vertical_alignment="center")
                with c1:
                    row = st.container(horizontal=True, gap="small", vertical_alignment="center")
                    row.markdown(f"**{name_of(a['entity_id'])}**")
                    row.badge(o["label"], icon=o["icon"], color=o["color"])
                    if a["id"] == focus:
                        row.badge("Open below", color="primary")
                    st.caption(f"Request: {(ev.get('text') or '')[:140]}")
                    st.caption(f"Next step: {a['owner_role']} · Follow-up: {ui.fmt_date(a['follow_up'])}")
                with c2:
                    st.button("Reviewing" if a["id"] == focus else "Review", key=f"open{a['id']}", width="stretch", on_click=goto,
                              args=("Approval center",), kwargs={"focus": a["id"]}, disabled=a["id"] == focus)
        a = next(x for x in items if x["id"] == focus)
        ent = store.entity(a["entity_id"])
        ev = event_for.get(a["id"], {"text": "", "id": a["related_id"]})
        o = ui.outcome(a, ent["name"])
        st.divider()
        st.html(f"<p class='qc-kicker'>Reviewing · {ent['name']}</p><p class='qc-headline'>{o['headline']}</p>")
        if (a.get("ai") or {}).get("claude_flagged_for_review"):
            st.warning("Claude flagged this for a closer look: " + a["ai"]["claude_flagged_for_review"],
                       icon=":material/flag:")
        staff_tasks(a, ev.get("text", ""))
        draft_col, ctx_col = st.columns([3, 2], gap="medium")
        with draft_col:
            st.html(f"<p class='qc-kicker'>Draft · to {a['to_addr']} · {ui.PURPOSE_LABEL.get(a['purpose'])}</p>")
            subj = st.text_input("Subject", a["subject"] or "", key=f"s{a['id']}")
            body = st.text_area("Message (edit before approving)", a["body"] or "", height=320, key=f"b{a['id']}")
            bar = st.container(horizontal=True, gap="small")
            approve = bar.button("Approve to simulated outbox", key=f"ap{a['id']}", type="primary",
                                 icon=":material/outbox:")
            reject = bar.button("Reject", key=f"rj{a['id']}", icon=":material/close:")
            fl = st.session_state.flash
            if fl and fl.get("action_id") == a["id"] and fl["kind"] != "ok":
                (st.warning if fl["kind"] == "hold" else st.error)(fl["msg"], icon=":material/info:")
            st.caption("Approval re-runs every policy check. If it passes, the message is recorded with status "
                       "recorded_not_sent. Nothing is delivered.")
        with ctx_col:
            st.html(f"<p class='qc-kicker'>Incoming message · {ev.get('id') or a['related_id']}</p>")
            st.html(f"<div class='qc-msg'>{_esc(ev.get('text', ''))}</div>")
            status, source = policy.contact_status(store, ent, a["purpose"], data.ts(a["at"]))
            st.html("<p class='qc-kicker' style='margin-top:.8rem'>Consent for this purpose</p>")
            st.markdown(ui.consent_line(a["purpose"], status, source))
            st.html("<p class='qc-kicker' style='margin-top:.8rem'>Policy</p>")
            st.markdown(o["reason"] + "".join(f"\n- {pt}" for pt in o["points"]))
            st.markdown(f"**Owner:** {a['owner_role']} · **Follow-up:** {ui.fmt_date(a['follow_up'])}")
            st.caption("Why Claude recommended it: " + (a["rationale"] or ""))
            policy_checklist(a.get("policy"))
        if approve:
            if subj != (a["subject"] or "") or body != (a["body"] or ""):
                # keep the person's edit with the draft, even if the re-check holds or blocks it
                store.x("UPDATE actions SET subject=?, body=? WHERE id=?", subj, body, a["id"])
                store.audit("Executive Director", "draft_edited", {"action_id": a["id"]}, a["at"])
            res = runner.approve(a["id"], data.ts(a["at"]), edited_body=body)
            if res["ok"]:
                st.session_state.flash = {"kind": "ok", "action_id": a["id"],
                                          "msg": f"Recorded in the simulated outbox for {ent['name']}. Status: "
                                                 "recorded_not_sent. Nothing was sent."}
            elif res.get("decision") == "hold":
                st.session_state.flash = {"kind": "hold", "action_id": a["id"],
                                          "msg": "Held: outgoing messages are paused. The policy re-check stopped it "
                                                 "and nothing was recorded. Resume outgoing messages, then approve."}
            else:
                st.session_state.flash = {"kind": "error", "action_id": a["id"],
                                          "msg": "Blocked at the approval re-check: " + str(res.get("reason"))}
            st.rerun()
        if reject:
            store.x("UPDATE actions SET status='rejected' WHERE id=?", a["id"])
            store.audit("Executive Director", "rejected", {"action_id": a["id"]}, a["at"])
            st.session_state.flash = {"kind": "error", "action_id": a["id"], "msg": f"Rejected the draft to {ent['name']}. Nothing was recorded."}
            st.rerun()

    elif q == "escalated":
        for a in items:
            ev = event_for.get(a["id"], {})
            with st.container(border=True):
                outcome_header(a, {"scenario": "", "event": {"id": a["related_id"]}, "at": a["at"]})
                pol = a.get("policy") or {}
                if pol.get("resources"):
                    st.error("Resources to share:\n\n" + "\n".join(f"- {r}" for r in pol["resources"]),
                             icon=":material/emergency:")
                phrases = ui.trigger_phrases(ev.get("text", ""))
                if phrases and not pol.get("resources"):
                    st.markdown("**Triggered by:** " + " · ".join(f"“{p}”" for p in phrases))
                orig = next((e.get("original_attached") for e in a.get("evidence") or [] if e.get("original_attached")),
                            ev.get("text"))
                st.html(f"<p class='qc-kicker'>Original message attached · {a['related_id']}</p>"
                        f"<div class='qc-quote'>{_esc(orig)}</div>")
                st.caption("Claude's reading: " + (a["rationale"] or ""))
                route_buttons(a, f"esc{a['id']}")
                policy_checklist(pol)

    elif q == "blocked":
        for a in items:
            o = ui.outcome(a, name_of(a["entity_id"]))
            with st.container(border=True):
                row = st.container(horizontal=True, gap="small", vertical_alignment="center")
                row.markdown(f"**{name_of(a['entity_id'])}**")
                row.badge(o["label"], icon=o["icon"], color=o["color"])
                if o["rule"]:
                    row.badge(o["rule"], icon=":material/gavel:", color="gray")
                st.markdown(f"{o['headline']} · {ui.PURPOSE_LABEL.get(a['purpose'], a['purpose'])}")
                st.markdown(f"**Why:** {o['reason']}")
                st.caption(f"Source: {a['related_id']} · {a['rationale'][:200] if a['rationale'] else ''}")

    elif q == "outbox":
        st.caption("Every item here was approved by a person and passed the policy re-check. Status is "
                   "recorded_not_sent: nothing was delivered.")
        for o_ in store.q("SELECT * FROM outbox ORDER BY id DESC"):
            a = store.action(o_["action_id"])
            with st.container(border=True):
                row = st.container(horizontal=True, gap="small", vertical_alignment="center")
                row.markdown(f"**{name_of(a['entity_id'])}** · {o_['to_addr']}")
                row.badge("Recorded · not sent", icon=":material/outbox:", color="green")
                if st.session_state.focus == a["id"]:
                    row.badge("Just approved", color="primary")
                st.markdown(f"**{o_['subject'] or '(no subject)'}** · {ui.PURPOSE_LABEL.get(o_['purpose'])} · "
                            f"{ui.fmt_time(o_['at'])}")
                with st.expander("Message as recorded"):
                    st.html(f"<div class='qc-msg'>{_esc(o_['body'])}</div>")
                st.button("Trace in audit trail", key=f"otr{o_['id']}", type="tertiary", icon=":material/timeline:",
                          on_click=goto, args=("Audit trail",), kwargs={"trace": a["id"]})

# ---------------------------------------------------------------- Relationships
elif nav == "Relationships":
    ents = store.q("SELECT id, name FROM entities WHERE canonical_id=id ORDER BY kind, name")
    people = [e for e in ents if store.facts(e["id"]) or store.q("SELECT 1 FROM gifts WHERE donor_id=?", e["id"])]
    top = st.container(horizontal=True, vertical_alignment="bottom")
    top.download_button("Export relationships (CSV)", export_csv(store, END_OF_DEMO), file_name="qwell_relationships.csv",
                        mime="text/csv", icon=":material/download:")
    if not people:
        st.info("No relationships yet. Run a scenario first.")
    else:
        labels = [f"{e['name']} ({e['id']})" for e in people]
        want = st.session_state.get("rel")
        default = next((i for i, l in enumerate(labels) if want and l.endswith(f"({want})")), 0)
        pick = st.selectbox("Relationship", labels, index=default)
        eid = pick.split("(")[-1].rstrip(")")
        ent = store.entity(eid)
        mem = runner.memory(eid, END_OF_DEMO)
        c1, c2 = st.columns(2, gap="medium")
        with c1, st.container(border=True):
            st.html("<p class='qc-kicker'>Contact permissions · as of the end of the demo</p>")
            for p in data.PURPOSES:
                stt, src = policy.contact_status(store, ent, p, END_OF_DEMO)
                st.markdown("- " + ui.consent_line(p, stt, src))
        with c2, st.container(border=True):
            st.html("<p class='qc-kicker'>Capacity · evidence only</p>")
            cap = mem.get("capacity")
            if cap:
                st.markdown(f"- **Past gifts:** {cap['past_gifts'] or 'None on file'}\n"
                            f"- **Stated range:** {cap['stated_range'] or 'None stated'}\n"
                            f"- **Interest in a larger gift:** {'Yes' if cap['interest_in_larger_gift'] else 'No'}\n"
                            f"- **Capacity unknown:** {'Yes' if cap['capacity_unknown'] else 'No'}")
            else:
                st.caption("No capacity record. Capacity is only assessed for donors, from their own words and gifts.")
        if mem.get("gifts"):
            st.html("<p class='qc-kicker'>Verified gifts · each traceable to its export row</p>")
            st.dataframe(mem["gifts"], hide_index=True)
        facts = store.facts(eid)
        verified = [f for f in facts if f["kind"] == "verified"]
        interp = [f for f in facts if f["kind"] == "interpretation"]
        cfg = {"quote": st.column_config.TextColumn("Exact quote", width="large"),
               "value": st.column_config.TextColumn("What it says", width="large")}
        st.html(f"<p class='qc-kicker'>Verified records · {len(verified)} · straight from a dated record</p>")
        if verified:
            st.dataframe([{"date": ui.fmt_time(f["date"]), "field": f["field"], "value": f["value"], "source": f["source"]}
                          for f in verified], hide_index=True, column_config=cfg)
        else:
            st.caption("No notes on file beyond the verified gifts above." if mem.get("gifts") else "No verified records yet.")
        st.html(f"<p class='qc-kicker'>Claude's interpretations · {len(interp)} · each kept with its exact quote</p>")
        if interp:
            st.dataframe([{"date": ui.fmt_time(f["date"]), "field": f["field"], "value": f["value"], "quote": f["quote"],
                           "source": f["source"]} for f in interp], hide_index=True, column_config=cfg)
        else:
            st.caption("None. Claude's readings appear here, separate from verified records.")
        st.html("<p class='qc-kicker'>Decisions · in time order</p>")
        mine = sorted((a for a in acts if a["entity_id"] == eid), key=lambda a: a["at"])
        st.dataframe([{"when": ui.fmt_time(a["at"]), "action": ui.ACTION_LABEL.get(a["action_type"], a["action_type"]),
                       "purpose": ui.PURPOSE_LABEL.get(a["purpose"], a["purpose"]),
                       "outcome": ui.OUTCOME.get(a["status"], ui.OUTCOME[None])[0], "owner": a["owner_role"],
                       "follow-up": a["follow_up"], "source": a["related_id"]} for a in mine] or None, hide_index=True)

# ---------------------------------------------------------------- Business evidence
elif nav == "Business evidence":
    rows = store.q("SELECT source_id, business_id, canonical_id, source_type, published, decision_maker_role, "
                   "contact_route, signal, confidence, use, reason FROM evidence ORDER BY use, source_id")
    if not rows:
        st.info("Business evidence loads with scenario 9, or with Replay all.")
    else:
        counts = {}
        for r in rows:
            counts[r["use"]] = counts.get(r["use"], 0) + 1
        cols = st.columns(len(counts))
        for c, (k, v) in zip(cols, sorted(counts.items())):
            c.metric(k.capitalize(), v, border=True)
        st.caption("Each source keeps its source id, date, confidence, decision-maker role and contact route. "
                   "Political-only, stale, closed and opted-out sources are not counted. Owner identity tags are never read.")
        st.dataframe(rows, hide_index=True, column_config={"reason": st.column_config.TextColumn("Reason", width="large")})

# ---------------------------------------------------------------- Audit trail
elif nav == "Audit trail":
    if not acts:
        st.info("No decisions yet. Run a scenario first.")
    else:
        opts = [a["id"] for a in acts]
        default = st.session_state.trace if st.session_state.trace in opts else opts[0]
        tid = st.selectbox("Trace one decision", opts, index=opts.index(default),
                           format_func=lambda i: f"#{i} · {name_of(store.action(i)['entity_id'])} · "
                                                 f"{ui.OUTCOME.get(store.action(i)['status'], ui.OUTCOME[None])[0]}")
        a = store.action(tid)
        o = ui.outcome(a, name_of(a["entity_id"]))
        with st.container(border=True):
            row = st.container(horizontal=True, gap="small", vertical_alignment="center")
            row.badge(o["label"], icon=o["icon"], color=o["color"])
            row.markdown(f"**{o['headline']}**")
            for r in ui.audit_rows_for(store, a):
                st.markdown(f"**{r['label']}**  \n"
                            f"<span style='color:rgba(36,33,43,.72)'>{ui.fmt_time(r['scenario_at']) or 'Live staff action'} · by {r['actor']}"
                            f"{' · ' + _esc(ui.audit_summary(r)) if ui.audit_summary(r) else ''}</span>",
                            unsafe_allow_html=True)
        log = store.q("SELECT id, scenario_at, actor, event, detail FROM audit ORDER BY id DESC")
        with st.expander(f"Full audit log · {len(log)} records"):
            st.dataframe([{**r, "detail": r["detail"][:300]} for r in log], hide_index=True,
                         column_config={"detail": st.column_config.TextColumn("detail", width="large")})

# ---------------------------------------------------------------- secondary demo details
with st.expander("Demo details: cost, de-duplication and data", icon=":material/info:"):
    c = runner.cost
    d1, d2, d3 = st.columns(3)
    d1.metric("Claude calls this session", c["calls"])
    d2.metric("Claude cost this session", f"${c['cost_usd']:.3f}")
    d3.metric("Tokens (input / output)", f"{c['input_tokens']:,} / {c['output_tokens']:,}")
    st.caption(f"Verified gifts: {len(store.q('SELECT 1 FROM gifts'))} · duplicate export rows ignored: "
               f"{len(store.q('SELECT 1 FROM duplicate_rows'))} · relationships: "
               f"{len(store.q('SELECT id FROM entities WHERE canonical_id=id'))} · model: "
               f"{'offline rules (no AI)' if os.environ.get('QWELL_OFFLINE') == '1' else os.environ.get('QWELL_MODEL', 'claude-opus-5-5')}")
    st.caption("All data is synthetic. Approved messages are recorded with status recorded_not_sent and never delivered.")

# ---------------------------------------------------------------- run the queued scenario(s) last,
# so the page above (including the previous result) stays on screen while Claude works.
if running is not None:
    try:
        while st.session_state.done < len(SCENARIOS):
            idx = st.session_state.done
            title, fn = SCENARIOS[idx]
            if run_status is not None:
                run_status.update(label=f"Running {idx + 1} of {len(SCENARIOS)} · {ui.display_title(title)}: "
                                        "reading the event, asking Claude, checking policy…")
            new = fn(runner)
            st.session_state.runs.append({"idx": idx, "title": title, "steps": new})
            st.session_state.steps += new
            st.session_state.done += 1
            if running != "all":
                break
    except Exception as e:  # keep the demo usable if the API fails
        st.session_state.flash = {"kind": "error", "action_id": None, "msg": f"Scenario failed: {e}"}
        st.error(f"Scenario failed: {e}")
    st.session_state.running = None
    st.rerun()
