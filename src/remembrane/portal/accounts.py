"""Accounts, sessions, claim links and approval links for the portal (docs/ACCOUNTS.md).

Kept in the same SQLite file as the person's memory, in tables of their own. Passwords are hashed with scrypt; session,
claim and approval tokens are random and only their SHA-256 hashes are stored.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    person TEXT PRIMARY KEY, name TEXT, email TEXT UNIQUE, pw_hash TEXT, created_at TEXT NOT NULL,
    created_by TEXT NOT NULL, claimed_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    hash TEXT PRIMARY KEY, person TEXT NOT NULL, created_at TEXT NOT NULL, ended TEXT
);
CREATE TABLE IF NOT EXISTS one_time_links (
    hash TEXT PRIMARY KEY, person TEXT NOT NULL, purpose TEXT NOT NULL, ref TEXT, created_at TEXT NOT NULL, used TEXT
);
CREATE TABLE IF NOT EXISTS portal_settings (
    person TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (person, key)
);
"""
DELEGATION = ("ask_me", "assign_roles", "full_control")


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _h(token: str) -> str:
    return hashlib.sha256((token or "").encode()).hexdigest()


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${key.hex()}"


def check_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, n, r, p, salt, key = stored.split("$")
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    return hmac.compare_digest(got.hex(), key)


class Accounts:
    def __init__(self, store):
        self.store = store
        self.db = store.db
        self.db.executescript(SCHEMA)

    # --- accounts ----------------------------------------------------------------------------------------------
    def create(self, person: str, name: str, email: str | None, password: str | None, created_by: str = "person") -> str:
        if email and self.db.execute("SELECT 1 FROM accounts WHERE email = ?", (email.lower(),)).fetchone():
            raise ValueError("an account with this email already exists")
        self.store.add_person(person, name)
        self.db.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?,?)",
                        (person, name, email.lower() if email else None,
                         hash_password(password) if password else None, _now(), created_by,
                         _now() if password else None))
        # the person's own memory starts with the owner policy
        self.store.policy(person, "owner")
        return person

    def account(self, person: str) -> dict | None:
        r = self.db.execute("SELECT * FROM accounts WHERE person = ?", (person,)).fetchone()
        return dict(r) if r else None

    def sign_in(self, email: str, password: str) -> str | None:
        """A new session token when the email and password match a claimed account."""
        r = self.db.execute("SELECT person, pw_hash FROM accounts WHERE email = ?", ((email or "").lower(),)).fetchone()
        if not r or not check_password(password or "", r["pw_hash"]):
            return None
        tok = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO sessions VALUES (?,?,?,NULL)", (_h(tok), r["person"], _now()))
        return tok

    def session(self, tok: str | None) -> str | None:
        if not tok:
            return None
        r = self.db.execute("SELECT person FROM sessions WHERE hash = ? AND ended IS NULL", (_h(tok),)).fetchone()
        return r["person"] if r else None

    def sign_out(self, tok: str | None) -> None:
        self.db.execute("UPDATE sessions SET ended = ? WHERE hash = ?", (_now(), _h(tok or "")))

    # --- one-time links (claim an account; approve a request) ----------------------------------------------------
    def new_link(self, person: str, purpose: str, ref: str | None = None) -> str:
        tok = secrets.token_urlsafe(24)
        self.db.execute("INSERT INTO one_time_links VALUES (?,?,?,?,?,NULL)", (_h(tok), person, purpose, ref, _now()))
        return tok

    def link(self, tok: str, purpose: str) -> dict | None:
        r = self.db.execute("SELECT * FROM one_time_links WHERE hash = ? AND purpose = ? AND used IS NULL",
                            (_h(tok), purpose)).fetchone()
        return dict(r) if r else None

    def use_link(self, tok: str) -> None:
        self.db.execute("UPDATE one_time_links SET used = ? WHERE hash = ?", (_now(), _h(tok)))

    def claim(self, tok: str, email: str, password: str) -> str:
        """The person sets their own sign-in on an account their agent created."""
        ln = self.link(tok, "claim")
        if not ln:
            raise ValueError("this claim link is not valid or was already used")
        if len(password or "") < 8:
            raise ValueError("choose a password of at least 8 characters")
        if self.db.execute("SELECT 1 FROM accounts WHERE email = ? AND person != ?",
                           (email.lower(), ln["person"])).fetchone():
            raise ValueError("an account with this email already exists")
        self.db.execute("UPDATE accounts SET email = ?, pw_hash = ?, claimed_at = ? WHERE person = ?",
                        (email.lower(), hash_password(password), _now(), ln["person"]))
        self.use_link(tok)
        return ln["person"]

    # --- settings ------------------------------------------------------------------------------------------------
    def setting(self, person: str, key: str, default: str) -> str:
        r = self.db.execute("SELECT value FROM portal_settings WHERE person = ? AND key = ?", (person, key)).fetchone()
        return r["value"] if r else default

    def set_setting(self, person: str, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO portal_settings VALUES (?,?,?)", (person, key, value))
