"""SQLite relationship memory, action queue, simulated outbox and audit trail."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "qwell_connect.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS entities(id TEXT PRIMARY KEY, kind TEXT, name TEXT, email TEXT,
  stage TEXT, canonical_id TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY, entity_id TEXT, kind TEXT, field TEXT,
  value TEXT, quote TEXT, source TEXT, date TEXT, confidence TEXT, recorded_at TEXT);
CREATE TABLE IF NOT EXISTS gifts(gift_key TEXT PRIMARY KEY, donor_id TEXT, date TEXT, amount REAL,
  platform TEXT, platform_id TEXT, reference TEXT, source_file TEXT, file_line INTEGER,
  duplicate_of_lines TEXT);
CREATE TABLE IF NOT EXISTS duplicate_rows(platform TEXT, platform_id TEXT, file_line INTEGER,
  kept_gift_key TEXT, reason TEXT, PRIMARY KEY(platform, platform_id, file_line));
CREATE TABLE IF NOT EXISTS capacity(donor_id TEXT PRIMARY KEY, past_gifts TEXT, stated_range TEXT,
  interest_in_larger_gift INTEGER, capacity_unknown INTEGER, evidence TEXT, assessed_at TEXT);
CREATE TABLE IF NOT EXISTS prefs(entity_id TEXT, purpose TEXT, status TEXT, source TEXT, since TEXT,
  PRIMARY KEY(entity_id, purpose));
CREATE TABLE IF NOT EXISTS evidence(source_id TEXT PRIMARY KEY, business_id TEXT, canonical_id TEXT,
  source_type TEXT, title TEXT, published TEXT, decision_maker_role TEXT, contact_route TEXT,
  signal TEXT, confidence TEXT, use TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS actions(id INTEGER PRIMARY KEY, scenario TEXT, entity_id TEXT, at TEXT,
  action_type TEXT, purpose TEXT, channel TEXT, to_addr TEXT, related_id TEXT, subject TEXT, body TEXT,
  rationale TEXT, evidence TEXT, owner_role TEXT, follow_up TEXT, status TEXT, policy TEXT, ai TEXT);
CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, action_id INTEGER UNIQUE, at TEXT, to_addr TEXT,
  channel TEXT, purpose TEXT, subject TEXT, body TEXT, status TEXT, mock_api TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, wall_at TEXT, scenario_at TEXT, actor TEXT,
  event TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
"""


class Store:
    def __init__(self, path=DEFAULT_DB, fresh=False):
        path = Path(path) if path != ":memory:" else path
        if fresh and path != ":memory:" and path.exists():
            path.unlink()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # ---- generic helpers
    def q(self, sql, *args):
        return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def x(self, sql, *args):
        cur = self.db.execute(sql, args)
        self.db.commit()
        return cur.lastrowid

    def audit(self, actor, event, detail=None, scenario_at=None):
        self.x("INSERT INTO audit(wall_at, scenario_at, actor, event, detail) VALUES(?,?,?,?,?)",
               datetime.now(timezone.utc).isoformat(timespec="seconds"), scenario_at, actor, event,
               json.dumps(detail or {}, default=str))

    # ---- settings
    def setting(self, key, default=None):
        r = self.q("SELECT value FROM settings WHERE key=?", key)
        return json.loads(r[0]["value"]) if r else default

    def set_setting(self, key, value, actor="staff"):
        self.x("INSERT OR REPLACE INTO settings VALUES(?,?)", key, json.dumps(value))
        self.audit(actor, f"setting:{key}", {"value": value})

    @property
    def paused(self):
        return bool(self.setting("pause_all_outgoing", False))

    # ---- entities and facts
    def upsert_entity(self, id, kind, name, email=None, stage=None, canonical_id=None, **data):
        cur = self.q("SELECT * FROM entities WHERE id=?", id)
        if cur:
            merged = json.loads(cur[0]["data"] or "{}") | data
            self.x("UPDATE entities SET name=?, email=COALESCE(?,email), stage=COALESCE(?,stage),"
                   " canonical_id=COALESCE(?,canonical_id), data=? WHERE id=?",
                   name, email, stage, canonical_id, json.dumps(merged), id)
        else:
            self.x("INSERT INTO entities VALUES(?,?,?,?,?,?,?)", id, kind, name, email, stage,
                   canonical_id or id, json.dumps(data))

    def entity(self, id):
        r = self.q("SELECT * FROM entities WHERE id=?", id)
        if not r:
            return None
        e = r[0]
        e["data"] = json.loads(e["data"] or "{}")
        return e

    def add_fact(self, entity_id, kind, field, value, source, date, quote=None, confidence="high"):
        """kind: 'verified' (straight from a record) or 'interpretation' (Claude's reading)."""
        if self.q("SELECT 1 FROM facts WHERE entity_id=? AND field=? AND value=? AND source=?",
                  entity_id, field, value, source):
            return
        self.x("INSERT INTO facts(entity_id, kind, field, value, quote, source, date, confidence, recorded_at)"
               " VALUES(?,?,?,?,?,?,?,?,?)", entity_id, kind, field, value, quote, source, date, confidence,
               datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def facts(self, entity_id):
        return self.q("SELECT * FROM facts WHERE entity_id=? ORDER BY date, id", entity_id)

    # ---- local preference overrides (opt-outs QWELL recorded itself)
    def set_pref(self, entity_id, purpose, status, source, since):
        self.x("INSERT OR REPLACE INTO prefs VALUES(?,?,?,?,?)", entity_id, purpose, status, source, since)

    def local_prefs(self, entity_id):
        return {r["purpose"]: r for r in self.q("SELECT * FROM prefs WHERE entity_id=?", entity_id)}

    # ---- actions
    def add_action(self, **a):
        for k in ("evidence", "policy", "ai"):
            a[k] = json.dumps(a.get(k), default=str)
        cols = ",".join(a)
        return self.x(f"INSERT INTO actions({cols}) VALUES({','.join('?' * len(a))})", *a.values())

    def action(self, id):
        r = self.q("SELECT * FROM actions WHERE id=?", id)
        if not r:
            return None
        a = r[0]
        for k in ("evidence", "policy", "ai"):
            a[k] = json.loads(a[k]) if a[k] else None
        return a

    def actions(self, scenario=None):
        ids = self.q("SELECT id FROM actions" + (" WHERE scenario=?" if scenario else "") + " ORDER BY id",
                     *([scenario] if scenario else []))
        return [self.action(r["id"]) for r in ids]
