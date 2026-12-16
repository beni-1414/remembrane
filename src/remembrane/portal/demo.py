"""The demo account: Natalie Reyes (held-out persona P7), from the store captured in the held-out run.

Her memory is the real capture from the held-out run (`results/capture/h7-r1/p7_pregnancy.sqlite`), frozen as
`demo_data/p7_pregnancy.sqlite` next to this file; each reset starts from a fresh copy of it, never changing it. Four agents are
bound under the shipped policies, and their past requests are real calls to context() with the stored plans (no model).
Her policies start as copies of the shipped templates: the nutrition app does not yet see her pregnancy, so the demo
can allow it on camera (a new version of that policy).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from remembrane.portal import logic
from remembrane.portal.accounts import Accounts
from remembrane.store import Store

ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).resolve().parent / "demo_data" / "p7_pregnancy.sqlite"
DEMO_DB = ROOT / "data" / "portal" / "demo.sqlite"
PERSON = "p7_pregnancy"
EMAIL, PASSWORD = "natalie@example.com", "remembrane-demo"

AGENTS = {   # key: (provider, id, verified how, name, policy, granted on)
    "assistant": ("nanda", "natalie-assistant", "claimed by Natalie", "Natalie's assistant", "owner", "2026-05-04"),
    "pharmacy": ("nanda", "capital-pharmacy-refills", "verified domain capitalpharmacy.example",
                 "Capital Pharmacy refill assistant", "refill", "2026-05-20"),
    "nutrition": ("nanda", "nourish-nutrition", "verified domain nourish.example", "Nourish nutrition app", "nutrition",
                  "2026-06-12"),
    "running": ("nanda", "trailmark-coach", "verified domain trailmark.example", "Trailmark Running coach", "fitness",
                "2026-05-04"),
    "clinic": ("nanda", "oak-city-pelvic-health", "verified domain oakcitypt.example",
               "Oak City Pelvic Health PT intake", "intake", "2026-10-28"),
}
RECORD_FROM = ["Cedar Fork OB/GYN", "Oakwood Family Medicine", "Raleigh Regional Medical Center"]
REQUESTS = [   # (agent, question, as of, time of day)
    ("pharmacy", "Which medicines are currently taken, and at what dose?", "2026-10-22", "09:14"),
    ("nutrition", "Any conditions or medicines that affect diet?", "2026-11-02", "19:40"),
    ("running", "What injuries or conditions should I plan training around?", "2026-11-05", "07:05"),
    ("clinic", "What injuries or conditions should I plan training around?", "2026-11-05", "10:32"),
]


def seed(path: Path = DEMO_DB) -> dict:
    """A fresh demo store at `path` (replacing any earlier one). Returns the keys and the approval link token."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for p in (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")):
        p.unlink(missing_ok=True)
    shutil.copyfile(SOURCE, path)
    s = Store(path)
    acc = Accounts(s)
    acc.create(PERSON, "Natalie Reyes", EMAIL, PASSWORD)
    s.db.execute("UPDATE persons SET name = ? WHERE id = ?", ("Natalie Reyes", PERSON))
    keys = {}
    for k, (prov, aid, how, name, pid, on) in AGENTS.items():
        s.policy(PERSON, pid)
        key = s.add_agent(prov, aid, how, name)
        s.bind(PERSON, key, pid, granted_by="you", granted_how="portal, signed in",
               until=None if pid == "owner" else "2027-05-01")
        s.db.execute("UPDATE bindings SET created_at = ? WHERE person = ? AND requester = ?",
                     (f"{on}T12:00:00+00:00", PERSON, key))
        s.db.execute("UPDATE agents SET first_seen = ? WHERE key = ?", (f"{on}T12:00:00+00:00", key))
        if pid != "owner":
            n = s.add_notice(PERSON, None, "access.granted", {"agent": key, "policy": pid})
            s.db.execute("UPDATE notices SET created_at = ?, acknowledged = ? WHERE id = ?",
                         (f"{on}T12:00:00+00:00", f"{on}T12:05:00+00:00", n))
        keys[k] = key
    for p in ("owner", "intake", "refill", "therapist", "fitness", "nutrition"):
        s.policy(PERSON, p)
    for agent, q, as_of, hhmm in REQUESTS:
        pid = s.binding(PERSON, keys[agent])
        logic.ask(s, PERSON, pid, q, as_of, keys[agent])
        did = s.db.execute("SELECT MAX(id) FROM disclosures").fetchone()[0]
        s.db.execute("UPDATE disclosures SET at = ? WHERE id = ?", (f"{as_of}T{hhmm}:00+00:00", did))
    # where her clinic record came from: the bundle names no organisation and carries no export date, so the practices
    # come from her synthetic world (eval/world_v4/p7_pregnancy/ehr.yaml, notes), marked synthetic; the dates come
    # from the record's own entries
    row = s.db.execute("SELECT id, detail FROM capture_log WHERE person = ? AND event = 'ehr.import'", (PERSON,)).fetchone()
    if row:
        first, last = s.db.execute("SELECT MIN(m.date), MAX(m.date) FROM mentions m JOIN items i ON i.id = m.item "
                                   "WHERE i.person = ? AND m.asserted_by = 'clinician'", (PERSON,)).fetchone()
        src = {"from": RECORD_FROM, "exported": None, "first_entry": first, "last_entry": last, "synthetic": True}
        s.db.execute("UPDATE capture_log SET detail = ? WHERE id = ?",
                     (json.dumps({**json.loads(row["detail"]), "source": src}), row["id"]))

    # one request waiting for Natalie's decision, with its one-time link
    cur = s.db.execute("INSERT INTO approval_requests (person, asked_by, what, created_at) VALUES (?,?,?,?)",
                       (PERSON, "nanda:stridelab-gait", json.dumps({
                           "provider": "nanda", "id": "stridelab-gait", "name": "StrideLab gait clinic booking assistant",
                           "verified_how": "verified domain stridelab.example", "policy": "intake", "days": 30}),
                        "2026-11-20T16:02:00+00:00"))
    s.add_notice(PERSON, None, "approval.waiting", {"agent": "nanda:stridelab-gait", "policy": "intake"})
    link = acc.new_link(PERSON, "approval", str(cur.lastrowid))
    s.db.close()
    return {"agents": keys, "approval_link": f"/approve/{link}"}
