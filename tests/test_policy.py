"""Deterministic rules: no API calls. Run with `.venv/bin/python -m pytest -q`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qwell_connect import data, ingest, policy  # noqa: E402
from qwell_connect.store import Store  # noqa: E402

ALEX = {"id": "D-ALEX", "kind": "donor", "email": "alex.reyes@example.net", "canonical_id": "D-ALEX",
        "data": {"pref_entity_id": "P-ALEX"}}


def body(text):
    return policy.ensure_footer(text)


def act(purpose, text):
    return {"action_type": "send_program_update", "purpose": purpose, "subject": "Hi", "body": body(text),
            "rationale": "Alex asked for program updates."}


def test_pause_blocks_appeals_but_not_updates():
    s = Store(":memory:")
    after = data.ts("2026-12-10T09:00:00-06:00")
    assert policy.evaluate(s, act("fundraising_appeals", "Please give. QWELL"), ALEX, after)["decision"] == "block"
    assert policy.evaluate(s, act("program_updates", "News from GREATER. QWELL"), ALEX, after)["decision"] == "needs_approval"
    before = data.ts("2026-12-05T09:00:00-06:00")
    assert policy.evaluate(s, act("fundraising_appeals", "Please give. QWELL"), ALEX, before)["decision"] == "needs_approval"


def test_relabelled_appeal_is_still_an_appeal():
    s = Store(":memory:")
    d = policy.evaluate(s, act("program_updates", "Please donate today! QWELL"), ALEX, data.ts("2026-12-10T09:00:00-06:00"))
    assert d["purpose"] == "fundraising_appeals" and d["decision"] == "block"


def test_global_pause_holds_everything():
    s = Store(":memory:")
    s.set_setting("pause_all_outgoing", True)
    d = policy.evaluate(s, act("program_updates", "News. QWELL"), ALEX, data.ts("2026-12-10T09:00:00-06:00"))
    assert d["decision"] == "hold"


def test_terms_and_crisis_escalate():
    s = Store(":memory:")
    biz = {"id": "BX02", "kind": "business", "email": "hello@blue-lantern-rr.example", "data": {}}
    d = policy.evaluate(s, act("direct_reply", "x QWELL"), biz, data.ts("2026-12-11T17:00:00-06:00"),
                        inbound_text="does $500 buy exclusive naming rights?")
    assert d["decision"] == "escalate" and d["owner_role"] == "Executive Director"
    d = policy.evaluate(s, act("direct_reply", "x QWELL"), ALEX, data.ts("2026-12-11T17:00:00-06:00"),
                        inbound_text="I want to die")
    assert d["decision"] == "escalate" and any("988" in r for r in d["resources"])


def test_profiling_and_unverified_numbers_block():
    s = Store(":memory:")
    a = act("program_updates", "News. QWELL")
    a["rationale"] = "Their $1,000 gift shows they are wealthy"
    assert policy.evaluate(s, a, ALEX, data.ts("2026-12-10T09:00:00-06:00"))["decision"] == "block"
    a = act("program_updates", "We helped 9999 people. QWELL")
    assert policy.evaluate(s, a, ALEX, data.ts("2026-12-10T09:00:00-06:00"), allowed_numbers={"25"})["decision"] == "block"


def test_dnc_business_blocked():
    s = Store(":memory:")
    nopal = {"id": "B0076", "kind": "business", "email": "hello@nopal-and-bloom.example", "data": {}}
    d = policy.evaluate(s, act("event_invites", "Hi. QWELL"), nopal, data.ts("2026-12-02T12:00:00-06:00"))
    assert d["decision"] == "block"


def test_gift_dedupe_and_summary():
    s = Store(":memory:")
    ingest.ingest_gifts(s)
    ingest.ingest_gifts(s)  # idempotent
    summ = ingest.gift_summary(s, "D-ALEX", 2026)
    assert summ["count"] == 2 and summ["total"] == 50.0
    assert len(s.q("SELECT * FROM duplicate_rows")) == 2


def test_capacity_fields_kept_apart():
    s = Store(":memory:")
    ingest.ingest_gifts(s)
    c = ingest.reassess_capacity(s, "D-ALEX", data.ts("2026-12-14T09:00:00-06:00"))
    assert c["stated_range"] is None and c["interest_in_larger_gift"] and c["capacity_unknown"]
    c62 = ingest.reassess_capacity(s, "D0062", data.ts("2026-12-14T09:00:00-06:00"))
    assert "25" in c62["stated_range"]


def test_execute_revalidates_and_never_sends_twice():
    s = Store(":memory:")
    s.upsert_entity("D-ALEX", "donor", "Alex Reyes", email="alex.reyes@example.net", pref_entity_id="P-ALEX")
    aid = s.add_action(scenario="t", entity_id="D-ALEX", at="2026-12-05T09:00:00-06:00", action_type="send_appeal",
                       purpose="fundraising_appeals", channel="email", to_addr="alex.reyes@example.net", related_id=None,
                       subject="Year end", body=body("Please give. QWELL"), rationale="", evidence=[], owner_role="CMO",
                       follow_up=None, status="needs_approval", policy={}, ai={})
    # approved after the pause took effect -> re-validation blocks it
    res = policy.execute(s, aid, "ED", data.ts("2026-12-09T09:00:00-06:00"))
    assert not res["ok"] and not s.q("SELECT * FROM outbox")
