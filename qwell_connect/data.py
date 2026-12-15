"""Read-only loaders for the pack's synthetic data. Never reads answer-keys/."""
import csv
import json
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
T2 = DATA / "fundraising" / "track2"
PURPOSES = ("fundraising_appeals", "program_updates", "volunteer_asks", "event_invites")


def _csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def ts(s: str) -> datetime:
    """Parse an ISO time with offset (a bare date counts as midnight Chicago)."""
    if len(s) == 10:
        s += "T00:00:00-06:00"
    return datetime.fromisoformat(s)


@lru_cache
def prospect_notes():
    return {n["note_id"]: n for n in _jsonl(T2 / "prospect_notes.jsonl")}


@lru_cache
def prospects_extra():
    return {r["business_id"]: r for r in _csv(T2 / "prospects_extra.csv")}


@lru_cache
def businesses():
    return {r["business_id"]: r for r in _csv(DATA / "shared" / "businesses.csv")}


@lru_cache
def alex_timeline():
    return {e["event_id"]: e for e in _jsonl(DATA / "story" / "alex_timeline.jsonl")}


@lru_cache
def alex_profile():
    return json.loads((DATA / "story" / "alex_profile.json").read_text())


@lru_cache
def capacity_evidence():
    return _csv(T2 / "capacity_evidence.csv")


@lru_cache
def program_updates():
    return {u["update_id"]: u for u in _jsonl(T2 / "program_updates.jsonl")}


@lru_cache
def campaigns():
    return {c["campaign_id"]: c for c in _csv(T2 / "campaign_calendar.csv")}


@lru_cache
def sponsors():
    return _csv(DATA / "shared" / "sponsors.csv")


def min_sponsor_tier_usd() -> int:
    return min(int(s["annual_amount_usd"]) for s in sponsors())


@lru_cache
def do_not_contact():
    rows = _csv(DATA / "fundraising" / "do_not_contact.csv")
    return {r["entity_id"]: r for r in rows} | {r["email"].lower(): r for r in rows}


@lru_cache
def pref_history():
    return _csv(DATA / "shared" / "contact_preferences_history.csv")


@lru_cache
def public_sources():
    return _csv(T2 / "public-sources" / "index.csv")


def export_rows(platform: str):
    """Rows of a platform export with their file line (header = line 1)."""
    name = {"actblue": "actblue_charities_export.csv", "betterunite": "betterunite_export.csv"}[platform]
    rows = _csv(T2 / "platform-exports" / name)
    for i, r in enumerate(rows):
        r["_file_line"] = i + 2
        r["_file"] = f"fundraising/track2/platform-exports/{name}"
    return rows


def prefs_as_of(entity_id: str, email: str, at: datetime) -> dict:
    """Replay the preference history up to `at` for one entity (by id or email)."""
    out = {p: {"status": "no_record", "source": None, "since": None} for p in PURPOSES}
    for r in pref_history():
        if r["entity_id"] != entity_id and r["email"].lower() != (email or "").lower():
            continue
        if ts(r["effective_at"]) <= at:
            out[r["purpose"]] = {"status": r["new_status"], "source": r["source"], "since": r["effective_at"]}
    return out


def next_weekday(d: date, weekday: int) -> date:
    """Next given weekday on or after d (Mon=0 ... Fri=4)."""
    from datetime import timedelta
    return d + timedelta(days=(weekday - d.weekday()) % 7)
