"""The store (docs/CAPTURE.md §7): items, mentions, edges and their evidence, per person, in one SQLite file.

Many people share a server; every row belongs to one person and no query crosses people. Status is never stored: it
is derived from mentions at read time (`remembrane.status`). Nothing is deleted by capture: endings and corrections
are new mentions.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS persons (
    id TEXT PRIMARY KEY, name TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY, person TEXT NOT NULL REFERENCES persons(id), kind TEXT NOT NULL, title TEXT NOT NULL,
    body_site TEXT, side TEXT, drug TEXT, timescale TEXT NOT NULL, relative TEXT, onset_age INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS items_person ON items(person);
CREATE TABLE IF NOT EXISTS item_codes (
    item TEXT NOT NULL REFERENCES items(id), system TEXT NOT NULL, code TEXT NOT NULL,
    PRIMARY KEY (item, system, code)
);
CREATE TABLE IF NOT EXISTS item_categories (
    item TEXT NOT NULL REFERENCES items(id), category TEXT NOT NULL, classified_by TEXT NOT NULL,
    PRIMARY KEY (item, category)
);
CREATE TABLE IF NOT EXISTS item_labels (
    item TEXT NOT NULL REFERENCES items(id), label TEXT NOT NULL, classified_by TEXT NOT NULL,
    PRIMARY KEY (item, label)
);
CREATE TABLE IF NOT EXISTS mentions (
    id TEXT PRIMARY KEY, item TEXT NOT NULL REFERENCES items(id), state TEXT NOT NULL, date TEXT, date_by TEXT,
    date_text TEXT, ongoing INTEGER NOT NULL DEFAULT 0, expected_end TEXT, end_by TEXT, dose TEXT, value TEXT, unit TEXT, note TEXT,
    asserted_by TEXT NOT NULL, reported_source TEXT, joined_by TEXT NOT NULL, conversation TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS mentions_item ON mentions(item);
CREATE TABLE IF NOT EXISTS edges (
    id TEXT PRIMARY KEY, person TEXT NOT NULL, from_item TEXT NOT NULL REFERENCES items(id), type TEXT NOT NULL,
    to_item TEXT NOT NULL REFERENCES items(id), date TEXT, asserted_by TEXT NOT NULL, reported_source TEXT,
    note TEXT, conversation TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS edges_person ON edges(person);
CREATE TABLE IF NOT EXISTS evidence (
    owner TEXT NOT NULL, owner_kind TEXT NOT NULL, source TEXT NOT NULL, message TEXT, said_on TEXT,
    quote TEXT NOT NULL, question TEXT
);
CREATE INDEX IF NOT EXISTS evidence_owner ON evidence(owner);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT NOT NULL, person TEXT NOT NULL, source_app TEXT, captured_through TEXT, gate TEXT, captured_at TEXT,
    seen INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (person, id)
);
CREATE TABLE IF NOT EXISTS excerpts (
    person TEXT NOT NULL, conversation TEXT NOT NULL, message TEXT NOT NULL, role TEXT NOT NULL, said_on TEXT,
    text TEXT NOT NULL, PRIMARY KEY (person, conversation, message)
);
CREATE TABLE IF NOT EXISTS policy_versions (
    person TEXT NOT NULL, policy TEXT NOT NULL, version INTEGER NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL,
    note TEXT, PRIMARY KEY (person, policy, version)
);
CREATE TABLE IF NOT EXISTS agents (
    key TEXT PRIMARY KEY, provider TEXT NOT NULL, id TEXT NOT NULL, verified_how TEXT, name TEXT, first_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bindings (
    person TEXT NOT NULL, requester TEXT NOT NULL, policy TEXT NOT NULL, created_at TEXT NOT NULL,
    granted_by TEXT, granted_how TEXT, until TEXT, revoked TEXT,
    PRIMARY KEY (person, requester)
);
CREATE TABLE IF NOT EXISTS tokens (
    hash TEXT PRIMARY KEY, person TEXT NOT NULL, requester TEXT NOT NULL, created_at TEXT NOT NULL, revoked TEXT
);
CREATE TABLE IF NOT EXISTS notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT, person TEXT NOT NULL, requester TEXT, type TEXT NOT NULL,
    payload TEXT NOT NULL, created_at TEXT NOT NULL, delivered TEXT, acknowledged TEXT
);
CREATE TABLE IF NOT EXISTS approval_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, person TEXT NOT NULL, asked_by TEXT NOT NULL, what TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL, decided_at TEXT, decided_how TEXT
);
CREATE TABLE IF NOT EXISTS disclosures (
    id INTEGER PRIMARY KEY AUTOINCREMENT, person TEXT NOT NULL, requester TEXT, policy TEXT, policy_version INTEGER,
    at TEXT NOT NULL, as_of TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS capture_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, person TEXT, conversation TEXT, at TEXT NOT NULL, event TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        self.db = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        """One unit of work: everything inside commits together or not at all (CAPTURE §6.9)."""
        self.db.execute("BEGIN")
        try:
            yield self
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    # --- persons ------------------------------------------------------------------------------------------------
    def add_person(self, person_id: str, name: str | None = None) -> str:
        self.db.execute("INSERT OR IGNORE INTO persons (id, name, created_at) VALUES (?, ?, ?)", (person_id, name, _now()))
        return person_id

    # --- items --------------------------------------------------------------------------------------------------
    def add_item(self, person: str, kind: str, title: str, timescale: str, *, body_site=None, side=None, drug=None,
                 relative=None, onset_age=None, item_id: str | None = None) -> str:
        iid = item_id or new_id("it")
        self.db.execute("INSERT INTO items (id, person, kind, title, body_site, side, drug, timescale, relative, "
                        "onset_age, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (iid, person, kind, title, body_site, side, drug, timescale, relative, onset_age, _now()))
        return iid

    def update_item(self, item_id: str, **fields) -> None:
        allowed = {"title", "body_site", "side", "drug", "timescale"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        if sets:
            self.db.execute(f"UPDATE items SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?",
                            (*sets.values(), item_id))

    def set_codes(self, item_id: str, codes: list[tuple[str, str]]) -> None:
        for system, code in codes:
            self.db.execute("INSERT OR IGNORE INTO item_codes VALUES (?, ?, ?)", (item_id, system, str(code)))

    def set_categories(self, item_id: str, categories: set[str], classified_by: str) -> None:
        self.db.execute("DELETE FROM item_categories WHERE item = ?", (item_id,))
        for c in sorted(categories):
            self.db.execute("INSERT INTO item_categories VALUES (?, ?, ?)", (item_id, c, classified_by))

    def merge_item(self, src: str, dst: str) -> None:
        """Fold item `src` into `dst` (same person): its mentions, codes and edges move over, categories are united,
        and `src` is removed. Used when a clinical record turns out to be something the person already reported."""
        a, b = self.item(src), self.item(dst)
        if not a or not b or a["person"] != b["person"] or src == dst:
            raise ValueError("merge needs two different items of the same person")
        self.db.execute("UPDATE mentions SET item = ? WHERE item = ?", (dst, src))
        self.db.execute("INSERT OR IGNORE INTO item_codes SELECT ?, system, code FROM item_codes WHERE item = ?", (dst, src))
        self.db.execute("UPDATE edges SET from_item = ? WHERE from_item = ?", (dst, src))
        self.db.execute("UPDATE edges SET to_item = ? WHERE to_item = ?", (dst, src))
        self.db.execute("DELETE FROM edges WHERE from_item = to_item")
        if a["categories"] - b["categories"]:
            self.set_categories(dst, b["categories"] | a["categories"], "code" if "code" in
                                (a["categories_by"], b["categories_by"]) else b["categories_by"])
        for table in ("item_codes", "item_categories", "item_labels"):
            self.db.execute(f"DELETE FROM {table} WHERE item = ?", (src,))
        self.db.execute("DELETE FROM items WHERE id = ?", (src,))

    def set_label_source(self, item_id: str, label: str, classified_by: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO item_labels VALUES (?, ?, ?)", (item_id, label, classified_by))

    def item(self, item_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return self._item(dict(r)) if r else None

    def items(self, person: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM items WHERE person = ? ORDER BY created_at, id", (person,)).fetchall()
        return [self._item(dict(r)) for r in rows]

    def _item(self, it: dict) -> dict:
        it["codes"] = [(r["system"], r["code"]) for r in
                       self.db.execute("SELECT system, code FROM item_codes WHERE item = ?", (it["id"],))]
        cats = self.db.execute("SELECT category, classified_by FROM item_categories WHERE item = ?", (it["id"],)).fetchall()
        it["categories"] = {r["category"] for r in cats}
        it["categories_by"] = cats[0]["classified_by"] if cats else "unresolved"
        it["labels_by"] = {r["label"]: r["classified_by"] for r in
                           self.db.execute("SELECT label, classified_by FROM item_labels WHERE item = ?", (it["id"],))}
        return it

    def items_with_code(self, person: str, system: str, code: str) -> list[dict]:
        rows = self.db.execute("SELECT i.id FROM items i JOIN item_codes c ON c.item = i.id WHERE i.person = ? "
                               "AND c.system = ? AND c.code = ?", (person, system, str(code))).fetchall()
        return [self.item(r["id"]) for r in rows]

    # --- mentions -----------------------------------------------------------------------------------------------
    def add_mention(self, item_id: str, state: str, asserted_by: str, joined_by: str, *, date=None, date_by=None,
                    date_text=None, ongoing=False, expected_end=None, end_by=None, dose=None, value=None, unit=None,
                    note=None, reported_source=None, conversation=None) -> str:
        mid = new_id("mn")
        if date and not date_by:
            date_by = "code"
        if expected_end and not end_by:
            end_by = "code"
        self.db.execute("INSERT INTO mentions (id, item, state, date, date_by, date_text, ongoing, expected_end, end_by, "
                        "dose, value, unit, note, asserted_by, reported_source, joined_by, conversation, created_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (mid, item_id, state, date, date_by, date_text, int(bool(ongoing)), expected_end, end_by, dose,
                         value, unit, note, asserted_by, reported_source, joined_by, conversation, _now()))
        return mid

    def mentions(self, item_id: str) -> list[dict]:
        rows = self.db.execute("SELECT rowid AS seq, * FROM mentions WHERE item = ? ORDER BY rowid", (item_id,)).fetchall()
        out = []
        for r in rows:
            m = dict(r)
            m["ongoing"] = bool(m["ongoing"])
            m["evidence"] = self.evidence(m["id"])
            out.append(m)
        return out

    # --- edges --------------------------------------------------------------------------------------------------
    def add_edge(self, person: str, from_item: str, type_: str, to_item: str, asserted_by: str, *, date=None,
                 reported_source=None, note=None, conversation=None) -> str:
        eid = new_id("ed")
        self.db.execute("INSERT INTO edges (id, person, from_item, type, to_item, date, asserted_by, reported_source, "
                        "note, conversation, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (eid, person, from_item, type_, to_item, date, asserted_by, reported_source, note,
                         conversation, _now()))
        return eid

    def edges(self, person: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM edges WHERE person = ? ORDER BY created_at, id", (person,)).fetchall()
        return [{**dict(r), "evidence": self.evidence(r["id"])} for r in rows]

    # --- evidence -----------------------------------------------------------------------------------------------
    def add_evidence(self, owner: str, owner_kind: str, source: str, quote: str, *, message=None, said_on=None,
                     question=None) -> None:
        self.db.execute("INSERT INTO evidence VALUES (?,?,?,?,?,?,?)",
                        (owner, owner_kind, source, message, said_on, quote, question))

    def evidence(self, owner: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM evidence WHERE owner = ?", (owner,))]

    # --- conversations and excerpts -----------------------------------------------------------------------------
    def conversation(self, person: str, conv_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM conversations WHERE person = ? AND id = ?", (person, conv_id)).fetchone()
        return dict(r) if r else None

    def record_conversation(self, person: str, conv_id: str, source_app: str | None, captured_through: str | None,
                            gate: dict | None, seen: int = 0) -> None:
        """`seen`: how many of the conversation's messages have been through capture (CAPTURE §2, idempotency)."""
        self.db.execute("INSERT OR REPLACE INTO conversations VALUES (?,?,?,?,?,?,?)",
                        (conv_id, person, source_app, captured_through, json.dumps(gate or {}), _now(), seen))

    def add_excerpt(self, person: str, conv_id: str, message: str, role: str, said_on: str | None, text: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO excerpts VALUES (?,?,?,?,?,?)",
                        (person, conv_id, message, role, said_on, text))

    def excerpts(self, person: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM excerpts WHERE person = ? ORDER BY said_on", (person,))]

    # --- policies and bindings (docs/POLICIES.md) -------------------------------------------------------
    def save_policy(self, person: str, body: dict, note: str | None = None) -> int:
        """A new, immutable version of one of the person's policies. Validated; raises ValueError with every problem."""
        from remembrane import policy as policy_mod
        errs = policy_mod.validate(body)
        if errs:
            raise ValueError("; ".join(errs))
        last = self.db.execute("SELECT MAX(version) AS v FROM policy_versions WHERE person = ? AND policy = ?",
                               (person, body["id"])).fetchone()["v"] or 0
        self.db.execute("INSERT INTO policy_versions VALUES (?,?,?,?,?,?)",
                        (person, body["id"], last + 1, json.dumps({**body, "version": last + 1}), _now(), note))
        return last + 1

    def policy(self, person: str, policy_id: str, version: int | None = None) -> dict | None:
        """The person's policy (latest version unless one is named). A shipped template is copied in on first use."""
        q = "SELECT body FROM policy_versions WHERE person = ? AND policy = ?"
        args: tuple = (person, policy_id)
        if version is not None:
            q, args = q + " AND version = ?", args + (version,)
        r = self.db.execute(q + " ORDER BY version DESC LIMIT 1", args).fetchone()
        if r:
            return json.loads(r["body"])
        if version is None:
            from remembrane import policy as policy_mod
            tpl = policy_mod.templates().get(policy_id)
            if tpl:
                mine = [self.policy(person, r["policy"]) for r in self.db.execute(
                    "SELECT DISTINCT policy FROM policy_versions WHERE person = ?", (person,))]
                self.save_policy(person, policy_mod.new_copy(tpl, mine),
                                 note=f"copied from template {policy_id} v{tpl.get('version', 1)}")
                return self.policy(person, policy_id)
        return None

    def policy_versions(self, person: str, policy_id: str) -> list[dict]:
        return [{"version": r["version"], "created_at": r["created_at"], "note": r["note"], "body": json.loads(r["body"])}
                for r in self.db.execute("SELECT * FROM policy_versions WHERE person = ? AND policy = ? ORDER BY version",
                                         (person, policy_id))]

    # --- agents, bindings, tokens, notices (docs/IDENTITY.md; identity itself is not built) ---------------------------
    def add_agent(self, provider: str, agent_id: str, verified_how: str | None = None, name: str | None = None) -> str:
        """An agent recorded by reference ({provider, id, verified_how}); returns its key "provider:id"."""
        key = f"{provider}:{agent_id}"
        self.db.execute("INSERT OR IGNORE INTO agents VALUES (?,?,?,?,?,?)",
                        (key, provider, agent_id, verified_how, name, _now()))
        return key

    def bind(self, person: str, requester: str, policy_id: str, granted_by: str = "person",
             granted_how: str | None = None, until: str | None = None) -> None:
        self.db.execute("INSERT OR REPLACE INTO bindings VALUES (?,?,?,?,?,?,?,NULL)",
                        (person, requester, policy_id, _now(), granted_by, granted_how, until))
        self.log(person, None, "binding.grant", requester=requester, policy=policy_id, granted_by=granted_by,
                 granted_how=granted_how, until=until)

    def revoke(self, person: str, requester: str) -> None:
        self.db.execute("UPDATE bindings SET revoked = ? WHERE person = ? AND requester = ?", (_now(), person, requester))
        self.log(person, None, "binding.revoke", requester=requester)

    def binding(self, person: str, requester: str) -> str | None:
        r = self.db.execute("SELECT policy, until, revoked FROM bindings WHERE person = ? AND requester = ?",
                            (person, requester)).fetchone()
        if not r or r["revoked"] or (r["until"] and r["until"] < _now()):
            return None
        return r["policy"]

    def issue_token(self, person: str, requester: str) -> str:
        """A bearer token for one agent acting for one person. Only its hash is stored."""
        import hashlib
        import secrets
        tok = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO tokens VALUES (?,?,?,?,NULL)",
                        (hashlib.sha256(tok.encode()).hexdigest(), person, requester, _now()))
        return tok

    def token(self, tok: str) -> tuple[str, str] | None:
        import hashlib
        r = self.db.execute("SELECT person, requester FROM tokens WHERE hash = ? AND revoked IS NULL",
                            (hashlib.sha256((tok or "").encode()).hexdigest(),)).fetchone()
        return (r["person"], r["requester"]) if r else None

    def add_notice(self, person: str, requester: str | None, type_: str, payload: dict) -> int:
        cur = self.db.execute("INSERT INTO notices (person, requester, type, payload, created_at) VALUES (?,?,?,?,?)",
                              (person, requester, type_, json.dumps(payload), _now()))
        return cur.lastrowid

    def notices(self, person: str, requester: str | None) -> list[dict]:
        rows = self.db.execute("SELECT * FROM notices WHERE person = ? AND (requester = ? OR requester IS NULL) "
                               "AND acknowledged IS NULL ORDER BY id", (person, requester)).fetchall()
        return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]

    def acknowledge_notices(self, person: str, ids: list[int] | None = None) -> int:
        """Mark notices as read (all of the person's unread ones when ids is None). Returns how many."""
        now = _now()
        if ids is None:
            cur = self.db.execute("UPDATE notices SET acknowledged = ? WHERE person = ? AND acknowledged IS NULL",
                                  (now, person))
        else:
            marks = ",".join("?" * len(ids))
            cur = self.db.execute(f"UPDATE notices SET acknowledged = ? WHERE person = ? AND acknowledged IS NULL "
                                  f"AND id IN ({marks})", (now, person, *ids))
        return cur.rowcount

    def log_disclosure(self, person: str, requester: str | None, policy_id: str | None, policy_version: int | None,
                       as_of: str, detail: dict) -> None:
        self.db.execute("INSERT INTO disclosures (person, requester, policy, policy_version, at, as_of, detail) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (person, requester, policy_id, policy_version, _now(), as_of, json.dumps(detail, default=str)))

    def disclosures(self, person: str) -> list[dict]:
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in
                self.db.execute("SELECT * FROM disclosures WHERE person = ? ORDER BY id", (person,))]

    # --- capture log ---------------------------------------------------------------------------------------------
    def log(self, person: str | None, conversation: str | None, event: str, **detail) -> None:
        self.db.execute("INSERT INTO capture_log (person, conversation, at, event, detail) VALUES (?,?,?,?,?)",
                        (person, conversation, _now(), event, json.dumps(detail, default=str)))

    def capture_log(self, conversation: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM capture_log", ()
        if conversation:
            q, args = q + " WHERE conversation = ?", (conversation,)
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in self.db.execute(q + " ORDER BY id", args)]
