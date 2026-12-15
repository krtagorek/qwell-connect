"""Streamlit UI checks with the offline rule-based engine (no API calls).

Run with `.venv/bin/python -m pytest -q tests`."""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("QWELL_OFFLINE", "1")
    monkeypatch.delenv("QWELL_MOCK_API", raising=False)
    monkeypatch.chdir(ROOT)


def app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    assert not at.exception
    return at


def click(at, label):
    next(b for b in at.button if b.label == label).click()
    at.run()
    assert not at.exception, at.exception
    return at


def html(at):
    return " ".join(h.proto.body for h in at.get("html"))


def actions(at):
    return at.session_state["store"].actions()


def test_juniper_then_blue_lantern_reach_the_right_workflows():
    at = click(app(), "Run next scenario")
    assert "Draft reply to Juniper Co-op is ready for your review" in html(at)
    assert "2 of 9" in html(at) and "Blue Lantern asks for naming rights" in html(at)
    jun = actions(at)[0]
    assert jun["status"] == "needs_approval" and jun["follow_up"] == "2026-12-18"
    at = click(at, "Run next scenario")
    assert "Escalated to the Executive Director. No draft was written." in html(at)
    blue = next(a for a in actions(at) if a["entity_id"] == "BX02")
    assert blue["status"] == "escalated" and blue["owner_role"] == "Executive Director" and blue["body"] is None
    md = " ".join(m.value for m in at.markdown)
    assert "Authority rule" in md and "naming rights" in md
    assert "Previous result" not in html(at)  # nothing running any more


def test_edit_and_approve_records_only_in_simulated_outbox():
    at = click(app(), "Run next scenario")
    at = click(at, "Open in Needs review")
    md = " ".join(w.value for w in at.warning)
    assert "Send the one-page sponsorship overview" in md  # staff follow-up visible before approval
    box = next(t for t in at.text_area if t.label.startswith("Message"))
    box.set_value(box.value.replace("QWELL\n", "Thanks again.\n\nQWELL\n", 1)).run()
    at = click(at, "Approve to simulated outbox")
    store = at.session_state["store"]
    out = store.q("SELECT * FROM outbox")
    assert len(out) == 1 and out[0]["status"] == "recorded_not_sent" and "Thanks again." in out[0]["body"]
    assert store.q("SELECT 1 FROM audit WHERE event='draft_edited'")
    assert store.q("SELECT 1 FROM audit WHERE event='approved_recorded_not_sent'")
    assert any("Nothing was sent" in s.value for s in at.success)


def test_global_pause_and_recheck_block_approval():
    at = click(app(), "Run next scenario")
    at.toggle(key="pause_toggle").set_value(True).run()
    assert at.session_state["store"].paused
    at = click(at, "Open in Needs review")
    at = click(at, "Approve to simulated outbox")
    store = at.session_state["store"]
    assert not store.q("SELECT 1 FROM outbox") and store.actions()[0]["status"] == "hold"
    assert any("Held" in w.value for w in at.warning)
    at.toggle(key="pause_toggle").set_value(False).run()
    at = click(at, "Approve to simulated outbox")
    assert len(store.q("SELECT 1 FROM outbox")) == 1


def test_replay_all_reset_and_every_view():
    at = click(app(), "Replay all")
    assert at.session_state["done"] == 9 and len(at.session_state["runs"]) == 9
    for view in ("Approval center", "Relationships", "Business evidence", "Audit trail"):
        at.session_state["nav"] = view
        at.run()
        assert not at.exception, (view, at.exception)
    at.session_state["nav"] = "Approval center"
    for q in ("review", "escalated", "blocked", "outbox"):
        at.session_state["queue"] = q
        at.run()
        assert not at.exception, (q, at.exception)
    at.session_state["nav"] = "Relationships"
    at.run()
    assert at.get("download_button"), "CSV export button missing"
    at.session_state["nav"] = "Replay"
    at.run()
    at = click(at, "Reset demo")
    assert at.session_state["done"] == 0 and not at.session_state["store"].actions()
