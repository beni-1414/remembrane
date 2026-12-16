"""What the portal pages compute, kept apart from the HTML so it can be tested (docs/PORTAL.md).

No paid model is called anywhere here: previews and demo requests use the stored plans for recommended questions,
and the broad plan for any other question (CONTEXT §4).
"""

from __future__ import annotations

import collections
import json
from contextlib import contextmanager

from remembrane import context as ctx
from remembrane import policy as policy_mod
from remembrane import status as status_mod
from remembrane import vocab

STATUS_GROUPS = (("Ongoing", ("active", "planned")), ("Needs an update", ("status unknown",)),
                 ("Your record and your words disagree", ("contested",)), ("Past", ("resolved", "stopped")),
                 ("What you said you don't have", ("absent",)))
CONDITION_KINDS = ("finding", "diagnosis", "exposure")
OTHER_SECTIONS = (("Medicines", ("medication",)), ("Allergies", ("allergy",)), ("Tests and measurements", ("measurement",)),
                  ("Appointments and procedures", ("care_event",)), ("Daily life", ("lifestyle",)),
                  ("Family history", ("family_history",)))


@contextmanager
def dry_run(store):
    """Everything inside is undone afterwards: a preview never saves a draft or logs a disclosure."""
    store.db.execute("SAVEPOINT preview")
    try:
        yield store
    finally:
        store.db.execute("ROLLBACK TO SAVEPOINT preview")
        store.db.execute("RELEASE SAVEPOINT preview")


def plans_for(questions: list[str]) -> dict[str, dict]:
    return {q: ctx.plan(q, None) for q in questions}


def known_questions() -> list[str]:
    return sorted(ctx._known_plans())


def ask(store, person: str, policy_id: str, question: str, as_of: str, requester: str | None) -> ctx.Response:
    """A request as an agent would make it (logged in the audit trail like any other)."""
    return ctx.context(store, person, policy_id, [question], as_of=as_of, requester=requester,
                       plans=plans_for([question]))


def preview(store, person: str, policy_id: str, question: str, as_of: str, draft_policy: dict | None = None) -> dict:
    """Exactly what context() would return under the policy (or a draft of it), without saving or logging anything;
    plus, for the owner's eyes only, a count of what stays hidden."""
    with dry_run(store):
        if draft_policy is not None:
            store.save_policy(person, draft_policy, note="draft (preview)")
        r = ctx.context(store, person, policy_id, [question], as_of=as_of, requester="preview",
                        plans=plans_for([question]))
        pol = store.policy(person, policy_id)
        hidden = hidden_summary(store, person, pol, as_of)
        shown_ids = set(r.audit.get("card") or []) | {s["item"] for s in r.audit.get("sections") or []
                                                       if not s.get("pointer")} | set(r.audit.get("whole_record") or [])
    return {"text": r.text, "tokens": r.tokens, "hidden": hidden, "shown": shown_ids}


def hidden_summary(store, person: str, pol: dict, as_of: str) -> dict:
    """What a policy keeps from an agent: items out of scope, counted by kind and by sensitive group."""
    scope = policy_mod.Scope(pol, store, person, as_of)
    inside = {it["id"] for it in scope.items()}
    out = [it for it in store.items(person) if it["id"] not in inside]
    by_kind = collections.Counter(it["kind"] for it in out)
    by_group = collections.Counter(g for it in out for g, cats in vocab.SENSITIVE_GROUPS.items()
                                   if set(it["categories"]) & cats)
    return {"total": len(out), "by_kind": dict(by_kind), "by_group": dict(by_group),
            "examples": [it["title"] for it in out][:8]}


def in_scope(store, person: str, pol: dict, as_of: str) -> tuple[list[dict], list[dict]]:
    scope = policy_mod.Scope(pol, store, person, as_of)
    inside = {it["id"] for it in scope.items()}
    items = store.items(person)
    return [it for it in items if it["id"] in inside], [it for it in items if it["id"] not in inside]


def health_view(store, person: str, as_of: str) -> dict:
    """My health: conditions grouped by status, then the other kinds of item."""
    rows = []
    for it in store.items(person):
        st = status_mod.derive(it, store.mentions(it["id"]), as_of)
        rows.append({**it, "st": st})
    rows.sort(key=lambda r: r["st"].last_news or "", reverse=True)
    groups = [(title, [r for r in rows if r["kind"] in CONDITION_KINDS and r["st"].status in statuses])
              for title, statuses in STATUS_GROUPS]
    others = [(title, [r for r in rows if r["kind"] in kinds]) for title, kinds in OTHER_SECTIONS]
    return {"groups": [(t, rs) for t, rs in groups if rs], "others": [(t, rs) for t, rs in others if rs]}


def agents(store, person: str) -> list[dict]:
    """Every agent that has or had access: identity, policy and version, who granted it, until when."""
    rows = store.db.execute(
        "SELECT b.*, a.provider, a.id AS agent_id, a.verified_how, a.name FROM bindings b "
        "LEFT JOIN agents a ON a.key = b.requester WHERE b.person = ? ORDER BY b.created_at", (person,)).fetchall()
    out = []
    for r in rows:
        r = dict(r)
        pol = store.policy(person, r["policy"]) or {}
        r["policy_name"] = pol.get("name") or r["policy"]
        r["policy_version"] = pol.get("version")
        r["policy_class"] = pol.get("class")
        r["active"] = store.binding(person, r["requester"]) is not None
        r["display"] = r.get("name") or r["requester"]
        out.append(r)
    return out


def agent_names(store) -> dict[str, str]:
    return {r["key"]: r["name"] or r["key"] for r in store.db.execute("SELECT key, name FROM agents")}


def disclosures(store, person: str) -> list[dict]:
    names = agent_names(store)
    out = []
    for d in reversed(store.disclosures(person)):
        if d.get("requester") == "preview":
            continue
        pol = store.policy(person, d["policy"], d["policy_version"]) if d.get("policy") else None
        note = next((v["note"] for v in store.policy_versions(person, d["policy"])
                     if v["version"] == d["policy_version"]), None) if pol else None
        out.append({**d, "who": names.get(d.get("requester") or "", d.get("requester") or "unknown"),
                    "policy_name": (pol or {}).get("name") or d.get("policy"),
                    "policy_note": note if note and note.startswith("you ") else None,
                    "items": received_items(d["detail"])})
    return out


def received_items(detail: dict) -> list[str]:
    ids = list(detail.get("whole_record") or []) + list(detail.get("card") or [])
    ids += [s["item"] for s in detail.get("sections") or [] if not s.get("pointer")]
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def item_recipients(store, person: str, item_id: str) -> list[dict]:
    return [d for d in disclosures(store, person) if item_id in d["items"]]


def own_policies(store, person: str) -> list[str]:
    ids = [r["policy"] for r in store.db.execute("SELECT DISTINCT policy FROM policy_versions WHERE person = ?",
                                                 (person,))]
    tpl = list(policy_mod.templates())
    return tpl + sorted(i for i in ids if i not in tpl)


# --- editing a policy (categories and sensitive groups are both part of it, POLICIES.md §1) -------------------------
def groups_allowed(pol: dict) -> dict[str, bool]:
    """Per sensitive group: may an agent under this policy see it?"""
    out = {}
    for g, cats in vocab.SENSITIVE_GROUPS.items():
        if pol["class"] == "owner":
            out[g] = True
        elif pol["class"] == "none":
            out[g] = False
        else:
            out[g] = bool(cats & policy_mod.effective_categories(pol))
    return out


def policy_categories(pol: dict) -> set[str]:
    """The non-sensitive categories a policy lists (wildcards expanded, labs that follow its conditions included):
    what the portal's category boxes show and edit. Sensitive groups are edited as groups."""
    cats = policy_mod.expand(pol.get("categories"))
    cats |= {policy_mod.LABS_FOLLOW[c] for c in cats if c in policy_mod.LABS_FOLLOW}
    return cats - vocab.SENSITIVE_CATEGORIES


def with_categories(pol: dict, cats: set[str]) -> dict:
    """The policy with its non-sensitive categories set to `cats`; the sensitive categories it lists stay."""
    body = {k: v for k, v in pol.items() if k != "version"}
    body["categories"] = sorted(cats) + [c for c in pol.get("categories") or [] if c in vocab.SENSITIVE_CATEGORIES]
    return body


def draft(pol: dict, cats: set[str] | None, groups: set[str]) -> dict | None:
    """The edited policy, or None when the edit changes nothing an agent could see."""
    q = with_categories(pol, cats) if cats and cats != policy_categories(pol) else \
        {k: v for k, v in pol.items() if k != "version"}
    if groups != {g for g, ok in groups_allowed(pol).items() if ok}:
        q = policy_mod.with_groups(q, groups)
    same = (policy_mod.effective_categories(q) == policy_mod.effective_categories(pol)
            and policy_mod.withheld_groups(q) == policy_mod.withheld_groups(pol))
    return None if same else q


def change_summary(store, person: str, pid: str, draft_policy: dict | None, as_of: str) -> dict:
    """Which items an agent under this policy would newly see, or no longer see, after the change."""
    pol = store.policy(person, pid)
    before = {it["id"]: it["title"] for it in in_scope(store, person, pol, as_of)[0]}
    with dry_run(store):
        if draft_policy is not None:
            store.save_policy(person, draft_policy, note="draft (preview)")
        pol2 = store.policy(person, pid)
        after = {it["id"]: it["title"] for it in in_scope(store, person, pol2, as_of)[0]}
    return {"added": sorted(after[i] for i in after.keys() - before.keys()),
            "removed": sorted(before[i] for i in before.keys() - after.keys())}


def save_change(store, person: str, pid: str, draft_policy: dict | None, note: str = "edited in the portal") -> dict:
    """Apply a confirmed change: a new version of the policy."""
    out = {}
    with store.transaction():
        if draft_policy is not None:
            out["policy_version"] = store.save_policy(person, draft_policy, note=note)
        store.add_notice(person, None, "policy.changed", {"policy": pid, **out})
    return out
