"""Policies as data (docs/POLICIES.md): templates, validation, effective categories and scope.

Pure functions over plain dicts; the store keeps each person's policy versions. Everything about what one requester
may see is in its policy, including the sensitive groups (no separate preference record).
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import yaml

from remembrane import status as status_mod
from remembrane import vocab

TEMPLATES_DIR = Path(__file__).parent / "policies"
CLASSES = ("owner", "clinical", "non_clinical", "none")
FILTER_KEYS = {"timescale", "status", "latest_news_within_days"}
CARD_KEYS = {"kinds", "status", "timescale", "categories", "latest_news_within_days"}
STATUSES = ("active", "contested", "status unknown", "resolved", "stopped", "absent", "planned", "recorded")
LABS_FOLLOW = {"cond_blood_immune": "lab_blood_count", "cond_kidney_urinary": "lab_kidney", "cond_thyroid": "lab_thyroid",
               "cond_diabetes_glucose": "lab_glucose", "cond_digestive_liver": "lab_liver",
               "cond_endocrine_metabolic": "lab_lipids", "cond_hiv_sti": "lab_hiv",
               "cond_substance_use": "lab_substance_use", "cond_reproductive": "lab_reproductive",
               "cond_mental_health": "lab_mental_health"}
WITHHELD_LINE = "Some information is withheld at the person's request."


def templates() -> dict[str, dict]:
    out = {}
    for f in sorted(TEMPLATES_DIR.glob("*.yaml")):
        p = yaml.safe_load(f.read_text(encoding="utf-8"))
        out[p["id"]] = p
    return out


def expand(categories: list[str]) -> set[str]:
    """Category names with wildcards (`cond_*`) expanded over the closed list."""
    out: set[str] = set()
    for c in categories or []:
        if c.endswith("*"):
            out |= {x for x in vocab.CATEGORIES if x.startswith(c[:-1])}
        elif c in vocab.CATEGORIES:
            out.add(c)
    return out


def validate(p: dict) -> list[str]:
    """Every problem with a policy, in words a person (or their agent) can act on. Empty when it is valid."""
    errs = []
    if not isinstance(p, dict):
        return ["a policy is a mapping"]
    if not p.get("id") or not isinstance(p["id"], str):
        errs.append("id: required")
    if p.get("class") not in CLASSES:
        errs.append(f"class: one of {', '.join(CLASSES)}")

    def cats(where, values):
        for c in values or []:
            if not (c.endswith("*") and expand([c])) and c not in vocab.CATEGORIES:
                errs.append(f"{where}: unknown category {c!r}")

    cats("categories", p.get("categories"))
    cats("exclude", p.get("exclude"))
    if "sensitive" in p:
        if not isinstance(p["sensitive"], list):
            errs.append("sensitive: a list of sensitive groups or sensitive categories")
        for x in p.get("sensitive") or []:
            if x not in vocab.SENSITIVE_GROUPS and x not in vocab.SENSITIVE_CATEGORIES:
                errs.append(f"sensitive: unknown sensitive group or category {x!r}")
    for c, days in (p.get("windows") or {}).items():
        cats("windows", [c])
        if not isinstance(days, int) or days <= 0:
            errs.append(f"windows.{c}: a number of days")
    for k, v in (p.get("filters") or {}).items():
        if k not in FILTER_KEYS:
            errs.append(f"filters: unknown key {k!r}")
    for i, a in enumerate(p.get("also") or []):
        for k in a:
            if k not in {"name", "kinds", "started_within_days", "not_during_ongoing", "edge"}:
                errs.append(f"also[{i}]: unknown key {k!r}")
        for kind in a.get("kinds") or []:
            if kind not in vocab.KINDS:
                errs.append(f"also[{i}]: unknown kind {kind!r}")
    for i, c in enumerate(p.get("card") or []):
        for k in c:
            if k not in CARD_KEYS:
                errs.append(f"card[{i}]: unknown key {k!r}")
        cats(f"card[{i}].categories", c.get("categories"))
        for s in c.get("status") or []:
            if s not in STATUSES:
                errs.append(f"card[{i}]: unknown status {s!r}")
    return errs


CLASS_DEFAULT_SENSITIVE = {"clinical": [g for g in vocab.SENSITIVE_GROUPS if g != "substance_use"],
                           "non_clinical": []}


def sensitive_list(p: dict) -> list[str]:
    """The sensitive groups (or single sensitive categories) this policy may see. Absent: the class default, clinical
    care sees every group but substance use (which needs the person's consent, 42 CFR Part 2), others see none."""
    if p["class"] == "owner":
        return list(vocab.SENSITIVE_GROUPS)
    if "sensitive" in p:
        return list(p["sensitive"] or [])
    return list(CLASS_DEFAULT_SENSITIVE.get(p["class"], []))


def visible_sensitive(p: dict) -> set[str]:
    out: set[str] = set()
    for x in sensitive_list(p):
        out |= vocab.SENSITIVE_GROUPS.get(x, {x} if x in vocab.SENSITIVE_CATEGORIES else set())
    return out


def _hidden_sensitive(p: dict) -> set[str]:
    """The sensitive categories this policy may not see."""
    return set(vocab.SENSITIVE_CATEGORIES) - visible_sensitive(p)


def withheld_groups(p: dict) -> list[str]:
    """Sensitive groups a clinical policy no longer sees because the person took them out (substance use is out by
    default and is not counted)."""
    if p["class"] != "clinical":
        return []
    have = set(sensitive_list(p))
    return [g for g in vocab.SENSITIVE_GROUPS if g != "substance_use" and g not in have]


def with_groups(p: dict, wanted: set[str]) -> dict:
    """The policy with its sensitive groups set to `wanted` (single sensitive categories already listed are kept).
    For a non-clinical policy an allowed group's categories join the policy's categories, and a group taken away
    leaves them."""
    q = {k: v for k, v in json.loads(json.dumps(p)).items() if k != "version"}
    singles = [x for x in sensitive_list(p) if x not in vocab.SENSITIVE_GROUPS]
    q["sensitive"] = [g for g in vocab.SENSITIVE_GROUPS if g in wanted] + singles
    if p["class"] == "non_clinical":
        keep = set(singles) | {c for g in wanted for c in vocab.SENSITIVE_GROUPS[g]}
        cats = [c for c in q.get("categories") or [] if c not in vocab.SENSITIVE_CATEGORIES or c in keep]
        have = expand(cats)
        q["categories"] = cats + sorted(c for g in wanted for c in vocab.SENSITIVE_GROUPS[g] if c not in have)
    return q


def new_copy(template: dict, existing: list[dict]) -> dict:
    """A person's first copy of a template. A clinical copy leaves out any sensitive group the person has taken out of
    every clinical policy she already has (her standing wish, e.g. "no clinician sees my mental health")."""
    q = json.loads(json.dumps(template))
    if q["class"] == "clinical":
        mine = [p for p in existing if p.get("class") == "clinical"]
        if mine:
            out = set.intersection(*(set(withheld_groups(p)) for p in mine))
            if out:
                q["sensitive"] = [g for g in sensitive_list(q) if g not in out]
    return q


def effective_categories(p: dict) -> set[str]:
    if p["class"] == "owner":
        return set(vocab.CATEGORIES)
    if p["class"] == "none":
        return set()
    cats = expand(p.get("categories"))
    cats |= {LABS_FOLLOW[c] for c in cats if c in LABS_FOLLOW}
    if p["class"] == "non_clinical":
        cats |= visible_sensitive(p)              # an allowed sensitive category joins a non-clinical policy
    cats -= expand(p.get("exclude"))
    cats -= _hidden_sensitive(p)
    return cats


def _days(a: str | None, b: str) -> int | None:
    if not a:
        return None
    return (dt.date.fromisoformat(b[:10]) - dt.date.fromisoformat(a[:10])).days


def _passes(entry: dict, item: dict, st: status_mod.Status, as_of: str) -> bool:
    """The filter keys shared by `filters` and card entries."""
    ts = entry.get("timescale")
    if ts == "chronic" and item.get("timescale") != "chronic":
        return False
    if ts == "not_chronic" and item.get("timescale") == "chronic":
        return False
    if entry.get("status") and st.status not in entry["status"]:
        return False
    if (n := entry.get("latest_news_within_days")) is not None:
        d = _days(st.last_news, as_of)
        if d is None or d > n:
            return False
    if entry.get("kinds") and item["kind"] not in entry["kinds"]:
        return False
    if entry.get("categories") and not set(item["categories"]) & set(entry["categories"]):
        return False
    return True


def _known(m: dict, as_of: str) -> bool:
    """A mention is known at `as_of` once it was said or recorded, and (unless planned) once its date has come."""
    said = min((e["said_on"][:10] for e in m.get("evidence") or [] if e.get("said_on")), default=None)
    if said and said > as_of[:10]:
        return False
    return m["state"] == "planned" or (status_mod.news_day(m) or as_of) <= as_of


class Scope:
    """What one policy lets one requester see of one person, at one moment (POLICIES §4)."""

    def __init__(self, p: dict, store, person: str, as_of: str):
        self.policy, self.store, self.person, self.as_of = p, store, person, as_of
        self.cats = effective_categories(p)
        self.blocked = _hidden_sensitive(p) | expand(p.get("exclude"))
        self._items = {it["id"]: it for it in store.items(person)}
        # only what was known at the moment of the request: said (or recorded) on or before it
        self._mentions = {i: [m for m in store.mentions(i) if _known(m, as_of)] for i in self._items}
        self._status = {i: status_mod.derive(it, self._mentions[i], as_of) for i, it in self._items.items()}
        self._in = {i for i in self._items if self._admits(i)}

    # -- read access ---------------------------------------------------------------------------------------------
    def items(self) -> list[dict]:
        return [self._items[i] for i in self._items if i in self._in]

    def item(self, iid: str) -> dict | None:
        return self._items.get(iid) if iid in self._in else None

    def mentions(self, iid: str) -> list[dict]:
        """An item's mentions as of the request (nothing later, except planned ones)."""
        return list(self._mentions.get(iid, [])) if iid in self._in else []

    def status(self, iid: str) -> status_mod.Status:
        return self._status[iid]

    def edges(self, iid: str) -> list[dict]:
        """Edges of an in-scope item whose other end is in scope too (CONTEXT §3)."""
        return [e for e in self.store.edges(self.person) if iid in (e["from_item"], e["to_item"])
                and e["from_item"] in self._in and e["to_item"] in self._in
                and (e.get("date") or "") <= self.as_of]

    @property
    def refused(self) -> bool:
        return self.policy["class"] == "none"

    @property
    def owner(self) -> bool:
        return self.policy["class"] == "owner"

    def withheld_line(self) -> str | None:
        """POLICIES §4: clinical requesters learn that something was withheld at the person's request, nothing more."""
        if self.policy["class"] != "clinical":
            return None
        opted = set()
        for g in withheld_groups(self.policy):
            opted |= vocab.SENSITIVE_GROUPS[g]
        if any(set(it["categories"]) & opted for it in self._items.values()):
            return WITHHELD_LINE
        return None

    def card(self) -> list[dict]:
        entries = self.policy.get("card") or []
        return [it for it in self.items()
                if any(_passes(e, it, self._status[it["id"]], self.as_of) for e in entries)]

    # -- the rule ------------------------------------------------------------------------------------------------
    def _admits(self, iid: str) -> bool:
        it, st = self._items[iid], self._status[iid]
        if not self._mentions[iid]:
            return False                                       # nothing known yet at this moment
        if self.owner:
            return True
        if self.refused:
            return False
        cats = set(it["categories"])
        if not cats:
            return False
        # exposures to other people (not food or substances) only for clinical requesters
        if it["kind"] == "exposure" and self.policy["class"] != "clinical" and not all(c.startswith("life_") for c in cats):
            return False
        if not _passes(self.policy.get("filters") or {}, it, st, self.as_of):
            return False
        if cats <= self.cats:
            windows = self.policy.get("windows") or {}
            for c in cats:
                if c in windows:
                    d = _days(st.last_news, self.as_of)
                    if d is None or d > windows[c]:
                        return False
            return True
        if cats & self.blocked:
            return False
        return any(self._also(a, it, st) for a in self.policy.get("also") or [])

    def _also(self, a: dict, it: dict, st: status_mod.Status) -> bool:
        if a.get("kinds") and it["kind"] not in a["kinds"]:
            return False
        if (n := a.get("started_within_days")) is not None:
            first = min((status_mod.news_day(m) or "" for m in self._mentions[it["id"]]), default="") or None
            d = _days(first, self.as_of)
            if d is None or d > n:
                return False
        if a.get("not_during_ongoing"):
            for other in self._items.values():
                if other["id"] != it["id"] and other.get("timescale") == "chronic" \
                        and self._status[other["id"]].status in ("active", "contested") \
                        and set(other["categories"]) & set(it["categories"]):
                    return False
        if e := a.get("edge"):
            ok = False
            for edge in self.store.edges(self.person):
                if edge["type"] == e.get("type") and edge["from_item"] == it["id"]:
                    other = self._items.get(edge["to_item"])
                    if other and other["kind"] == e.get("to_kind"):
                        ok = True
            if not ok:
                return False
        return True
