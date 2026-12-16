"""Getting health information out (docs/CONTEXT.md): plan → scope → match → order → render → budget → audit.

`context(store, person, policy_id, questions, ...)` returns the text for the requester and logs the disclosure. The
planner only translates questions into the closed vocabularies; code enforces scope, so a plan can never widen what a
requester sees.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from remembrane import policy as policy_mod
from remembrane import render, rxnorm, vocab
from remembrane.status import news_day

_PROMPT = Path(__file__).parent / "prompts" / "planner.md"
PLANS_FILE = Path(__file__).parent / "policies" / "plans.json"   # recommended questions, planned in advance (§10)
PLAN_SCHEMA = {"type": "object", "properties": {
    "kinds": {"type": "array", "items": {"type": "string"}}, "body_sites": {"type": "array", "items": {"type": "string"}},
    "categories": {"type": "array", "items": {"type": "string"}}, "names": {"type": "array", "items": {"type": "string"}},
    "window_days": {"type": ["integer", "null"]}, "current_only": {"type": "boolean"},
    "full_history": {"type": "boolean"}}, "required": ["kinds", "body_sites", "categories", "names"]}
EMPTY_PLAN = {"kinds": [], "body_sites": [], "categories": [], "names": [], "window_days": None, "current_only": False,
              "full_history": False}
_RANK = {"active": 0, "contested": 0, "planned": 0, "status unknown": 1, "recorded": 1, "resolved": 2, "stopped": 2,
         "absent": 2}


# --- planning (§4) -----------------------------------------------------------------------------------------------
def clean_plan(raw: dict) -> dict:
    """Code checks every value against the closed lists and drops what isn't on them."""
    p = dict(EMPTY_PLAN)
    p["kinds"] = [k for k in raw.get("kinds") or [] if k in vocab.KINDS]
    p["body_sites"] = [b for b in raw.get("body_sites") or [] if b in vocab.BODY_SITES and b != "none"]
    p["categories"] = [c for c in raw.get("categories") or [] if c in vocab.CATEGORIES]
    p["names"] = [n.strip() for n in raw.get("names") or [] if isinstance(n, str) and n.strip()][:10]
    w = raw.get("window_days")
    p["window_days"] = w if isinstance(w, int) and 0 < w <= 3650 else None
    p["current_only"] = bool(raw.get("current_only"))
    p["full_history"] = bool(raw.get("full_history"))
    return p


def _known_plans() -> dict:
    return json.loads(PLANS_FILE.read_text(encoding="utf-8")) if PLANS_FILE.exists() else {}


def plan(question: str, llm=None, use_known: bool = True) -> dict:
    """A recommended question's stored plan, else the planner's (cached by the LLM client), else the empty plan."""
    known = _known_plans().get(question.strip()) if use_known else None
    if known is not None:
        return clean_plan(known)
    if llm is None:
        return dict(EMPTY_PLAN)
    system = _PROMPT.read_text(encoding="utf-8").format(kinds=", ".join(vocab.KINDS),
                                                         body_sites=", ".join(vocab.BODY_SITES),
                                                         categories=", ".join(vocab.CATEGORIES))
    try:
        return clean_plan(llm.json(system, question.strip(), PLAN_SCHEMA, max_tokens=800, tag="context.plan")["data"])
    except Exception:  # noqa: BLE001 - a failed plan falls back to the broad answer, never to nothing
        return dict(EMPTY_PLAN)


# --- matching (§5) -----------------------------------------------------------------------------------------------
def _names_match(names: list[str], item: dict) -> list[str]:
    hits = []
    title = item["title"].lower()
    codes = {(s, c) for s, c in item.get("codes") or []}
    for n in names:
        low = n.lower().replace("the ", "")
        if low and (low in title or title in low):
            hits.append(n)
            continue
        if item["kind"] == "medication":
            ing = rxnorm.approximate_ingredient(n)
            if ing and (("rxnorm", str(ing["rxcui"])) in codes or ing["name"].lower() == title):
                hits.append(n)
                continue
        if item["kind"] == "measurement" and (obs := rxnorm.observation_code(n)):
            if ("loinc", obs["loinc"]) in codes:
                hits.append(n)
    return hits


def match(scope, p: dict) -> list[tuple[dict, list[str]]]:
    """Items in scope hitting any facet of the plan, with their reasons. An empty plan matches everything in scope."""
    items = scope.items()
    if p["current_only"]:
        items = [it for it in items if scope.status(it["id"]).status in ("active", "contested", "planned")]
    facets = p["kinds"] or p["body_sites"] or p["categories"] or p["names"] or p["window_days"]
    if not facets:
        return [(it, ["broad question"]) for it in items]
    out = []
    for it in items:
        why = []
        if it["kind"] in p["kinds"]:
            why.append(f"kind {it['kind']}")
        site = it.get("body_site")
        if p["body_sites"]:
            if (not site or site == "whole_body") and it["kind"] in ("finding", "diagnosis"):
                why.append("not tied to one body site")
            elif site and any(vocab.sites_compatible(site, b) for b in p["body_sites"]):
                why.append(f"body site {site}")
        if cats := set(it["categories"]) & set(p["categories"]):
            why.append("category " + ", ".join(sorted(cats)))
        if names := _names_match(p["names"], it):
            why.append("name " + ", ".join(names))
        if p["window_days"]:
            recent = [m for m in scope.mentions(it["id"]) if news_day(m) and
                      policy_mod._days(news_day(m), scope.as_of) is not None and
                      0 <= policy_mod._days(news_day(m), scope.as_of) <= p["window_days"]]
            if recent:
                why.append(f"news in the last {p['window_days']} days")
        if why:
            out.append((it, why))
    if not out:                                           # no match at all: keyword search before giving up (§5)
        words = {w for n in p["names"] for w in n.lower().split() if len(w) > 2}
        out = [(it, ["keyword"]) for it in items if words & set(it["title"].lower().split())]
    return out


def _weak(why: list[str]) -> bool:
    """Matched only by kind or by having no body site: generous matches that come after the specific ones."""
    return all(w.startswith(("kind ", "not tied")) for w in why)


def order(scope, matches: list[tuple[dict, list[str]]]) -> list[tuple[dict, list[str]]]:
    """§6: specific matches before kind-only ones; then status, chronic first, most recent news first."""
    def key(m):
        it, why = m
        st = scope.status(it["id"])
        return (1 if _weak(why) else 0, _RANK.get(st.status, 1), 0 if it.get("timescale") == "chronic" else 1,
                "".join(chr(0x10FFFF - ord(c)) for c in (st.last_news or "")))
    return sorted(matches, key=key)


def with_partners(scope, ordered: list[tuple[dict, list[str]]]) -> list[tuple[dict, list[str]]]:
    """Each matched item brings the items it is joined to by an edge in scope, right after it. One hop only."""
    out, seen = [], set()
    for it, why in ordered:
        if it["id"] in seen:
            continue
        out.append((it, why))
        seen.add(it["id"])
        for e in scope.edges(it["id"]):
            other = e["to_item"] if e["from_item"] == it["id"] else e["from_item"]
            if other not in seen and (o := scope.item(other)):
                out.append((o, [f"linked to {it['title']}"]))
                seen.add(other)
    return out


# --- the response (§7) -------------------------------------------------------------------------------------------
@dataclass
class Response:
    text: str
    tokens: int
    audit: dict = field(default_factory=dict)


def default_budget(n_questions: int) -> int:
    return min(30000, 10000 + 2000 * max(0, n_questions - 1))


def _apps(store, person: str) -> dict[str, str]:
    return {r["id"]: r["source_app"] for r in store.db.execute(
        "SELECT id, source_app FROM conversations WHERE person = ?", (person,)) if r["source_app"]}


def context(store, person: str, policy_id: str, questions: list[str], *, as_of: str, budget: int | None = None,
            requester: str | None = None, llm=None, plans: dict[str, dict] | None = None, rerank=None) -> Response:
    """`rerank(question, [(item, text)]) -> [scores]`: an optional similarity re-rank within the specific and the weak
    matches (an embedding check, tried in the evaluation; not used by default)."""
    pol = store.policy(person, policy_id)
    scope = policy_mod.Scope(pol, store, person, as_of)
    budget = budget or default_budget(len(questions))
    audit = {"questions": questions, "plans": [], "card": [], "sections": [], "budget": budget}

    def done(text: str) -> Response:
        r = Response(text, render.tokens(text), audit)
        store.log_disclosure(person, requester, pol["id"], pol.get("version"), as_of,
                             {**audit, "tokens": r.tokens, "text": text})     # what was shared, for the audit trail
        return r

    if scope.refused:
        audit["refused"] = True
        return done("No health information is shared with this requester.")

    titles = {it["id"]: it["title"] for it in scope.items()}
    apps = _apps(store, person)

    def text_of(it, full=False):
        return render.item_text(it, scope.status(it["id"]), scope.mentions(it["id"]), scope.edges(it["id"]), titles,
                                apps, full_history=full, owner=scope.owner)

    # the owner gets the whole record when it fits (§9), with whole histories if those fit too
    if scope.owner:
        everything = order(scope, [(it, ["whole record"]) for it in scope.items()])
        for full in (True, False):
            whole = "\n\n".join(text_of(it, full) for it, _ in everything)
            if render.tokens(whole) <= budget:
                audit["whole_record"] = [it["id"] for it, _ in everything]
                audit["whole_histories"] = full
                return done(whole or "Nothing is recorded yet.")

    plans_used = [(plans or {}).get(q) or plan(q, llm) for q in questions]
    base = dict(audit)
    # whole histories when everything that would be shown still fits; otherwise the latest few mentions and a
    # summary line (§8). Naive truncation hid doses and standing instructions in older mentions (found in the evaluation).
    text, a, skipped = _assemble(True, scope, questions, plans_used, budget, text_of, rerank, base)
    if skipped:
        text2, a2, skipped2 = _assemble(False, scope, questions, plans_used, budget, text_of, rerank, base)
        if len(skipped2) < len(skipped):
            text, a = text2, a2
    audit.clear()
    audit.update(a)
    return done(text)


def _assemble(full_all: bool, scope, questions, plans_used, budget, text_of, rerank, base: dict):
    """One rendering of the response: the safety card, then each question's matches in turns, whole items only.
    Returns the text, its audit and the items left out for lack of room."""
    audit = {**base, "plans": [], "card": [], "sections": [], "whole_histories": full_all}
    skipped: set[str] = set()
    parts: list[str] = []
    written: dict[str, int] = {}           # item id → question number it was written under (0: the safety card)
    card = order(scope, [(it, ["safety card"]) for it in scope.card()])
    if card:
        parts.append("Safety card\n" + "\n\n".join(text_of(it, full_all) for it, _ in card))
        for it, _ in card:
            written[it["id"]] = 0
            audit["card"].append(it["id"])
    if line := scope.withheld_line():
        parts.append(line)
    used = render.tokens("\n\n".join(parts))

    # each question's matches, ordered, partners attached
    queues = []
    for q, p in zip(questions, plans_used):
        audit["plans"].append(p)
        ordered = order(scope, match(scope, p))
        if rerank is not None and ordered:
            scores = rerank(q, [(it, text_of(it)) for it, _ in ordered])
            ranked = sorted(zip(ordered, scores), key=lambda x: (1 if _weak(x[0][1]) else 0, -x[1]))
            ordered = [o for o, _ in ranked]
        queues.append(with_partners(scope, ordered))
    # each item's home: the safety card, else the first question it answers (§7, "in question order")
    home: dict[str, int] = dict(written)
    for qi, queue in enumerate(queues):
        for it, _ in queue:
            home.setdefault(it["id"], qi + 1)
    sections: list[list[tuple[str, bool, str]]] = [[] for _ in questions]     # (item id, is pointer, text)
    full_written: set[str] = set(written)
    pos = [0] * len(questions)
    headers = [f"Question {i + 1}: {q}" for i, q in enumerate(questions)]
    used += sum(render.tokens(h) + 2 for h in headers)
    # fill in turns, whole items only (§7)
    progress = True
    while progress:
        progress = False
        for qi in range(len(questions)):
            while pos[qi] < len(queues[qi]):
                it, why = queues[qi][pos[qi]]
                pos[qi] += 1
                body = text_of(it, full_all or audit["plans"][qi]["full_history"])
                is_ptr = False
                if home[it["id"]] != qi + 1:
                    ptr = (f"{it['title']} (with its history and links): see the safety card" if home[it["id"]] == 0
                           else render.pointer(it, home[it["id"]]))
                    if render.tokens(body) > render.tokens(ptr):
                        body, is_ptr = ptr, True
                cost = render.tokens(body) + 2
                if used + cost > budget:
                    if not is_ptr:
                        skipped.add(it["id"])
                    continue                       # this one doesn't fit; a smaller one may
                sections[qi].append((it["id"], is_ptr, body))
                used += cost
                if not is_ptr:
                    full_written.add(it["id"])
                audit["sections"].append({"question": qi + 1, "item": it["id"], "why": why, "pointer": is_ptr,
                                          "mentions": [] if is_ptr else [m["id"] for m in scope.mentions(it["id"])]})
                progress = True
                break
    # a pointer whose item never made it into the response is dropped
    sections = [[(i, ptr, t) for i, ptr, t in sec if not ptr or i in full_written] for sec in sections]
    for qi, h in enumerate(headers):
        texts = [t for _, _, t in sections[qi]]
        parts.append(h + "\n" + ("\n\n".join(texts) if texts else "Nothing recorded matches this."))
    return "\n\n".join(parts), audit, skipped - full_written
