"""Portable CSV export: one row per relationship with stage, source, permissions and next action."""
import csv
import io

from . import data, policy


def export_rows(store, at):
    rows = []
    for e in store.q("SELECT id FROM entities WHERE canonical_id=id ORDER BY kind, id"):
        ent = store.entity(e["id"])
        acts = [a for a in store.actions() if a["entity_id"] == ent["id"]]
        if not acts and not store.facts(ent["id"]):
            continue
        last = acts[-1] if acts else {}
        facts = store.facts(ent["id"])
        cap = store.q("SELECT * FROM capacity WHERE donor_id=?", ent["id"])
        row = {"id": ent["id"], "kind": ent["kind"], "name": ent["name"], "stage": ent["stage"],
               "source": facts[0]["source"] if facts else "",
               **{f"perm_{p}": policy.contact_status(store, ent, p, at)[0] for p in data.PURPOSES},
               "next_action": f"{last.get('action_type', '')} ({last.get('status', '')})",
               "owner_role": last.get("owner_role") or "", "follow_up": last.get("follow_up") or "",
               "capacity_past_gifts": cap[0]["past_gifts"] if cap else "",
               "capacity_stated_range": cap[0]["stated_range"] if cap else "",
               "capacity_interest_in_larger_gift": bool(cap[0]["interest_in_larger_gift"]) if cap else "",
               "capacity_unknown": bool(cap[0]["capacity_unknown"]) if cap else ""}
        rows.append(row)
    return rows


def export_csv(store, at, path=None):
    rows = export_rows(store, at)
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    if path:
        open(path, "w", newline="").write(buf.getvalue())
    return buf.getvalue()
