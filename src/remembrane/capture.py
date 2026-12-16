"""The code side of capture (docs/CAPTURE.md §6): check an extraction's proposal, then write it.

`review()` returns the problems worth one more extraction round (CAPTURE §6: "retry"). `apply()` writes the proposal,
applying the fallbacks for whatever is still wrong: invalid entries are dropped, sensitive body sites get both
categories, failed identity checks become new items. Every item is written in its own transaction, so one bad entry
never costs another (guarantee 8).

The proposal is the extractor's JSON (CAPTURE §5): {"new_items": [...], "mentions": [...], "edges": [...],
"not_recorded": [...]}.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from remembrane import codes, dates, rxnorm, status, vocab
from remembrane.store import Store

SOURCE_CONVERSATION = "conversation"


@dataclass
class Turn:
    id: str
    role: str          # "user" | "assistant"
    text: str
    said_on: str       # ISO date (or datetime)


@dataclass
class Conversation:
    person: str
    id: str
    turns: list[Turn]
    source_app: str | None = None
    # the check-in only (checkin.py): the person's answer (message id) -> the item its question asked about. Set by
    # code, never from a posted conversation; empty for every other conversation.
    asked_about: dict[str, str] = field(default_factory=dict)

    def turn(self, message_id: str) -> Turn | None:
        return next((t for t in self.turns if t.id == message_id), None)

    def question_before(self, message_id: str) -> str | None:
        idx = next((i for i, t in enumerate(self.turns) if t.id == message_id), None)
        if idx is None:
            return None
        prev = next((t for t in reversed(self.turns[:idx]) if t.role == "assistant"), None)
        return prev.text if prev else None


@dataclass
class Problem:
    where: str          # e.g. "mentions[2]", "new_items[n1]"
    message: str        # written for the model, as retry feedback

    def __str__(self) -> str:
        return f"{self.where}: {self.message}"


@dataclass
class Result:
    items_created: list[str] = field(default_factory=list)
    mentions_written: list[str] = field(default_factory=list)
    edges_written: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# --- text helpers --------------------------------------------------------------------------------------------------
def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip()


def quote_in(quote: str, text: str) -> bool:
    q = norm(quote).strip(" .,;:!?\"'")
    return bool(q) and q in norm(text)


_RELATIVE = re.compile(r"\b(today|tonight|yesterday|tomorrow|this (morning|afternoon|evening|week)|last (night|week|month)"
                       r"|right now|now|currently|recently|lately|again)\b", re.I)
_VALUE = re.compile(r"\b\d+(\.\d+)?\s*(mg/dl|mmol/l|mmhg|%|kg|lbs?|bpm|°[cf])(?![a-z])", re.I)
_PLACEHOLDER = {"", "unknown", "n/a", "na", "none", "null", "not stated", "unspecified", "?"}


def _clean(v):
    if isinstance(v, str) and v.strip().lower() in _PLACEHOLDER:
        return None
    return v.strip() if isinstance(v, str) else v


def _words_in(name: str, text: str) -> bool:
    n = norm(name)
    return bool(n) and re.search(rf"\b{re.escape(n)}\b", norm(text)) is not None


# --- 6.1 validate and repair ------------------------------------------------------------------------------------------
def validate(proposal: dict) -> tuple[dict, list[str]]:
    """Drop what is invalid, keep the rest (CAPTURE §6.1). Returns (clean proposal, drop messages)."""
    drops: list[str] = []
    out = {"new_items": [], "mentions": [], "edges": [], "not_recorded": []}
    if not isinstance(proposal, dict):
        return out, ["the reply was not a JSON object"]
    refs = set()
    for i, it in enumerate(proposal.get("new_items") or []):
        if not isinstance(it, dict) or it.get("kind") not in vocab.KINDS or not _clean(it.get("title")) or not it.get("ref"):
            drops.append(f"new_items[{i}]: needs a ref, a kind from the list and a title")
            continue
        it = {k: _clean(v) for k, v in it.items()}
        where = f'new_items[{it["ref"]}]'
        for field, allowed in (("body_site", vocab.BODY_SITES), ("side", vocab.SIDES), ("timescale", vocab.TIMESCALES)):
            if it.get(field) not in allowed:
                if it.get(field):
                    drops.append(f'{where}: {field} "{it[field]}" is not in the list; pick one from the list or leave it empty')
                it[field] = None
        cats = proposal["new_items"][i].get("categories") or []
        if bad := [c for c in cats if c not in vocab.CATEGORIES]:
            drops.append(f'{where}: categories {bad} are not in the list; use only categories from the list')
        it["categories"] = [c for c in cats if c in vocab.CATEGORIES]
        it["drug_candidates"] = [c for c in (proposal["new_items"][i].get("drug_candidates") or []) if isinstance(c, str)]
        refs.add(it["ref"])
        out["new_items"].append(it)
    for i, m in enumerate(proposal.get("mentions") or []):
        if not isinstance(m, dict) or not m.get("item") or m.get("state") not in vocab.STATES:
            drops.append(f"mentions[{i}]: needs an item and a state from the list")
            continue
        ev = [e for e in (m.get("evidence") or []) if isinstance(e, dict) and e.get("message_id") and e.get("quote")]
        if not ev:
            drops.append(f"mentions[{i}]: needs evidence (message_id and quote)")
            continue
        m = {**{k: _clean(v) for k, v in m.items() if k != "evidence"}, "evidence": ev}
        for field, allowed in (("body_site", vocab.BODY_SITES), ("side", vocab.SIDES)):
            if m.get(field) not in allowed:
                if m.get(field):
                    drops.append(f'mentions[{i}]: {field} "{m[field]}" is not in the list; pick one from the list or '
                                 f'leave it empty')
                m[field] = None
        m["ongoing"] = bool(m.get("ongoing"))
        m["linked_by_person"] = bool(m.get("linked_by_person"))
        out["mentions"].append(m)
    for i, e in enumerate(proposal.get("edges") or []):
        if not isinstance(e, dict) or e.get("type") not in vocab.EDGE_TYPES or not e.get("from") or not e.get("to"):
            drops.append(f"edges[{i}]: needs from, to and a type from the list")
            continue
        ev = [x for x in (e.get("evidence") or []) if isinstance(x, dict) and x.get("message_id") and x.get("quote")]
        out["edges"].append({**{k: _clean(v) for k, v in e.items() if k != "evidence"}, "evidence": ev})
    out["not_recorded"] = [n for n in (proposal.get("not_recorded") or []) if isinstance(n, dict)]
    return out, drops


# --- the context code needs ------------------------------------------------------------------------------------------
@dataclass
class Context:
    store: Store
    conv: Conversation
    candidates: set[str]                     # existing item ids the extractor was shown (or fetched by request)
    context_only: frozenset[str] = frozenset()   # messages captured before (a grown conversation): never evidence again
    gate: object = None                          # the decision model, for the private-content check (notecheck.py)

    def said_on(self, evidence: list[dict]) -> str:
        for e in evidence:
            t = self.conv.turn(e["message_id"])
            if t:
                return t.said_on[:10]
        return self.conv.turns[-1].said_on[:10] if self.conv.turns else ""


def _person_items(ctx: Context) -> list[dict]:
    return ctx.store.items(ctx.conv.person)


# --- 6.2 evidence ------------------------------------------------------------------------------------------------------
def _evidence_problems(where: str, evidence: list[dict], ctx: Context) -> list[Problem]:
    out = []
    for e in evidence:
        t = ctx.conv.turn(e["message_id"])
        if t is None:
            out.append(Problem(where, f'message {e["message_id"]} is not in the excerpt'))
        elif t.role != "user":
            out.append(Problem(where, f'message {e["message_id"]} is the agent\'s, not the person\'s: only the '
                                      f'person\'s own words are evidence'))
        elif t.id in ctx.context_only:
            out.append(Problem(where, f'message {e["message_id"]} was captured before and is context only; record '
                                      f'only what the new messages say'))
        elif not quote_in(e["quote"], t.text):
            out.append(Problem(where, f'the quote "{e["quote"]}" is not word for word in message {e["message_id"]}'))
    return out


# --- 6.3 drugs ---------------------------------------------------------------------------------------------------------
@dataclass
class DrugResolution:
    rxcui: str | None
    name: str | None
    atc: list[str]
    classified_by: str      # code | model | unresolved
    problem: str | None = None


def _quotes_of(ref: str, proposal: dict) -> str:
    return " ".join(e["quote"] for m in proposal["mentions"] if m["item"] == ref for e in m["evidence"])


def resolve_drug(item: dict, proposal: dict) -> DrugResolution:
    """CAPTURE §6.3: the drug as said, accepted only when the person named it; generic candidates only through
    RxNorm; otherwise unresolved."""
    said = item.get("drug_said") or item.get("title")
    words = _quotes_of(item["ref"], proposal)
    named = bool(said) and _words_in(said, words)
    problem = None if named else (f'the drug "{said}" is not named in the person\'s words; a drug new to the person '
                                  f'must be named in their own words')
    # RxNorm is checked even when the name is missing, so one retry hears about both problems
    ing = rxnorm.approximate_ingredient(said) if said else None
    how = "code"
    if not ing:
        for cand in item.get("drug_candidates") or []:
            ing = rxnorm.approximate_ingredient(cand)
            if ing:
                how = "model"     # RxNorm confirms the drug exists; the brand-to-generic step was the model's
                break
    if not ing:
        return DrugResolution(None, None, [], "unresolved", problem)
    if problem:
        return DrugResolution(None, None, [], "unresolved", problem)
    info = rxnorm.product_info(ing["rxcui"])
    atc = sorted({a["id"] for a in info.get("atc") or []})
    return DrugResolution(ing["rxcui"], ing["name"], atc, how)


def _found_in_rxnorm(item: dict) -> bool:
    """Whether RxNorm knows the drug as said or one of its candidates (cached lookups)."""
    return any(rxnorm.approximate_ingredient(n) for n in [item.get("drug_said") or item.get("title"),
                                                          *(item.get("drug_candidates") or [])] if n)


def _lay_fit(words: str, item: dict) -> bool | None:
    """Whether a lay term in the person's words ("water pill") fits this medication's ATC class; None if no lay term."""
    lay = rxnorm.lay_term_classes(words)
    if not lay:
        return None
    atc = [c for s, c in item["codes"] if s == "atc"]
    return any(a.startswith(p) for _, ps in lay for p in ps for a in atc)


# --- 6.4 / 6.5 per new item -----------------------------------------------------------------------------------------
@dataclass
class Planned:
    """What code decided for one new item before writing."""
    ref: str
    kind: str
    title: str
    body_site: str | None
    side: str | None
    timescale: str
    categories: set[str]
    categories_by: str
    codes: list[tuple[str, str]]
    drug: str | None = None
    drug_by: str | None = None
    relative: str | None = None
    onset_age: int | None = None
    join_existing: str | None = None     # code identity: an existing item with the same RxNorm ingredient / LOINC


def _other_names(ref: str, proposal: dict, existing: list[dict], own: set[str] = frozenset()) -> list[str]:
    """Names of other health things: drugs and diagnoses elsewhere in the proposal or the person's record. `ref` is a
    new item's ref or an existing item's id; its own names (and `own`) are never counted."""
    names = []
    for it in proposal["new_items"]:
        if it["ref"] == ref:
            continue
        if it["kind"] == "medication":
            names += [n for n in (it.get("drug_said"), it.get("title")) if n]
        elif it["kind"] in ("diagnosis",):
            names.append(it["title"])
    for it in existing:
        if it["id"] == ref:
            own = set(own) | {norm(it["title"])}
            continue
        if it["kind"] in ("medication", "diagnosis"):
            names.append(it["title"])
    own = {norm(o) for o in own if o}
    return [n for n in {norm(n) for n in names} if len(n) >= 4 and n not in own
            and not any(n in o or o in n for o in own)]


def plan_item(it: dict, proposal: dict, ctx: Context, existing: list[dict]) -> tuple[Planned, list[Problem]]:
    where = f'new_items[{it["ref"]}]'
    problems: list[Problem] = []
    kind = it["kind"]
    title = _RELATIVE.sub("", it["title"]).strip(" ,.;") or it["title"]
    item_codes: list[tuple[str, str]] = []
    drug = drug_by = None
    join = None

    if kind == "medication":
        d = resolve_drug(it, proposal)
        if d.problem:
            problems.append(Problem(where, d.problem))
        if not d.rxcui and not (d.problem and _found_in_rxnorm(it)):
            tried = ", ".join(f'"{n}"' for n in [it.get("drug_said") or it["title"], *(it.get("drug_candidates") or [])])
            problems.append(Problem(where, f"RxNorm (the US drug vocabulary) recognises none of {tried}. If you know "
                                           f"other generic names or spellings for this drug (for example its US name), "
                                           f"put them in drug_candidates; otherwise leave it as it is"))
        drug_by = d.classified_by
        if d.rxcui:
            drug = d.rxcui
            title = d.name
            item_codes += [("rxnorm", d.rxcui)] + [("atc", a) for a in d.atc]
            same = ctx.store.items_with_code(ctx.conv.person, "rxnorm", d.rxcui)
            join = same[0]["id"] if same else None
    if kind == "measurement":
        if obs := rxnorm.observation_code(title):
            item_codes.append(("loinc", obs["loinc"]))
            same = ctx.store.items_with_code(ctx.conv.person, "loinc", obs["loinc"])
            join = same[0]["id"] if same else None

    cats, cats_by = codes.merge(codes.from_codes(item_codes, title), it.get("categories"))
    if kind == "allergy":
        cats, cats_by = {"allergy"} | (cats & vocab.SENSITIVE_CATEGORIES), cats_by if cats_by != "unresolved" else "code"
    if kind == "family_history":
        cats = cats | {"family_history"}
        cats_by = cats_by if cats_by != "unresolved" else "model"
    if not cats:
        problems.append(Problem(where, "needs at least one category from the list"))
    if it.get("body_site") in vocab.SENSITIVE_SITES and not cats & {"cond_reproductive", "cond_hiv_sti"}:
        problems.append(Problem(where, f'an item at {it["body_site"]} must carry cond_reproductive, cond_hiv_sti or '
                                       f'both: choose what fits'))

    # 6.5: a title names one thing; numbers with units belong in measurements
    for other in _other_names(it["ref"], proposal, existing, {title, it.get("title"), it.get("drug_said")}):
        if _words_in(other, title):
            problems.append(Problem(where, f'the title names another health thing ("{other}"); keep one thing per item '
                                           f'and use an edge'))
    if kind in ("finding", "diagnosis") and _VALUE.search(title):
        problems.append(Problem(where, "a value with a unit belongs in a measurement mention, not in this title"))

    timescale = it.get("timescale") or vocab.DEFAULT_TIMESCALE.get(kind, "weeks")
    if kind in ("allergy", "family_history"):
        timescale = "chronic"
    onset = it.get("onset_age")
    try:
        onset = int(onset) if onset is not None else None
    except (TypeError, ValueError):
        onset = None
    return Planned(it["ref"], kind, title, it.get("body_site"), it.get("side"), timescale, cats, cats_by, item_codes,
                   drug, drug_by, it.get("relative") if kind == "family_history" else None, onset, join), problems


def _answers_question_about(m: dict, item: dict, ctx: Context) -> bool:
    """The mention rests on the person's answer to a check-in question about this very item ("Is the low energy still
    going on?" / "Yes, still tired"): answering it is the person linking the two (CAPTURE §6.7)."""
    asked = ctx.conv.asked_about
    return bool(asked) and any(asked.get(e.get("message_id")) == item["id"] for e in m.get("evidence") or [])


# --- 6.7 identity --------------------------------------------------------------------------------------------------
def identity_problem(m: dict, item: dict, ctx: Context) -> str | None:
    """Why a mention can't join this existing item (ONTOLOGY rule 6.6), or None."""
    if item is None or item["person"] != ctx.conv.person:
        return "the item does not exist"
    if item["id"] not in ctx.candidates:
        return "the item was not among the candidates shown"
    if m.get("linked_by_person"):
        return None
    if vocab.sides_clash(m.get("side"), item.get("side")):
        return f'the sides clash ({m.get("side")} vs {item.get("side")})'
    if not vocab.sites_compatible(m.get("body_site"), item.get("body_site")):
        return f'the body sites don\'t match ({m.get("body_site")} vs {item.get("body_site")})'
    if m["state"] == "present" and item.get("timescale") != "chronic":
        st = status.derive(item, ctx.store.mentions(item["id"]), ctx.said_on(m["evidence"]))
        if st.status == "status unknown" and not _answers_question_about(m, item, ctx):
            return "the item went quiet past its window: a recurrence is a new item unless the person links them"
    return None


# --- review: everything worth a retry ---------------------------------------------------------------------------------
def review(proposal: dict, ctx: Context) -> tuple[dict, list[Problem], list[str]]:
    """(clean proposal, problems for the model, what code dropped or cleaned). Every drop is also a problem: any
    mistake code catches gets the one retry."""
    clean, drops = validate(proposal)
    problems: list[Problem] = []
    existing = _person_items(ctx)
    refs = {it["ref"] for it in clean["new_items"]}
    for i, m in enumerate(clean["mentions"]):
        where = f"mentions[{i}]"
        problems += _evidence_problems(where, m["evidence"], ctx)
        if m["item"] not in refs:
            item = ctx.store.item(m["item"])
            if (why := identity_problem(m, item, ctx)) and item is None:
                problems.append(Problem(where, f'item {m["item"]} {why}'))
            elif item and m["state"] not in vocab.STATES_BY_KIND[item["kind"]]:
                problems.append(Problem(where, f'state {m["state"]} is not valid for a {item["kind"]}'))
            if item and item["kind"] == "medication" and _lay_fit(" ".join(e["quote"] for e in m["evidence"]), item) is False:
                problems.append(Problem(where, f'the person\'s words describe a different kind of drug than {item["title"]}'))
        else:
            kind = next(it["kind"] for it in clean["new_items"] if it["ref"] == m["item"])
            if m["state"] not in vocab.STATES_BY_KIND[kind]:
                problems.append(Problem(where, f'state {m["state"]} is not valid for a {kind}'))
        kind = next((it["kind"] for it in clean["new_items"] if it["ref"] == m["item"]), None) \
            or (ctx.store.item(m["item"]) or {}).get("kind")
        if kind == "measurement" and m["state"] == "present" and m.get("value") in (None, ""):
            problems.append(Problem(where, "a measurement records a reading the person gives (a number, or a result "
                                           "such as \"positive\"); with no reading, record the condition they "
                                           "describe as a finding"))
        for field in _out_of_place(kind, m):     # dropped here and again when written; no retry needed
            drops.append(f'{where}: a {kind} has no {field} ("{m[field]}"): only a '
                         f'{"measurement has a value" if field == "value" else "medication has a dose"}; '
                         f'put the detail in the note')
        note = m.get("note") or ""
        for other in _other_names(m["item"], clean, existing):
            if note and _words_in(other, note):
                problems.append(Problem(where, f'the note names another health thing ("{other}"); notes describe this '
                                               f'item only'))
    # everything code had to drop or clean goes back to the model too (one retry covers all problems)
    problems += [Problem(*d.split(": ", 1)) if ": " in d else Problem("reply", d) for d in drops]
    for it in clean["new_items"]:
        if not any(m["item"] == it["ref"] for m in clean["mentions"]):
            problems.append(Problem(f'new_items[{it["ref"]}]', "a new item needs at least one mention"))
            continue
        _, ps = plan_item(it, clean, ctx, existing)
        problems += ps
    problems += _private_content(clean, ctx)
    for i, e in enumerate(clean["edges"]):
        where = f"edges[{i}]"
        if not e["evidence"]:
            problems.append(Problem(where, "an edge needs the person's own words for it (evidence)"))
        problems += _evidence_problems(where, e["evidence"], ctx)
        for end in (e["from"], e["to"]):
            if end not in refs and ctx.store.item(end) is None:
                problems.append(Problem(where, f"{end} is neither a new item's ref nor an existing item"))
        if e["from"] == e["to"]:
            problems.append(Problem(where, "an edge joins two different items"))
        if e["type"] == "due_to":       # ONTOLOGY §5: the first end is what was caused
            from_kind = next((it["kind"] for it in clean["new_items"] if it["ref"] == e["from"]), None) \
                or (ctx.store.item(e["from"]) or {}).get("kind")
            if from_kind and from_kind not in vocab.DUE_TO_EFFECTS:
                problems.append(Problem(where, f'due_to starts from what was caused (a finding, diagnosis, allergy or '
                                               f'lifestyle), not a {from_kind}: a {from_kind} isn\'t caused by a '
                                               f'condition; if the person said why it is taken, use taken_for'))
        if e["type"] == "taken_for":    # ONTOLOGY §5: the far end is the reason
            to_kind = next((it["kind"] for it in clean["new_items"] if it["ref"] == e["to"]), None) \
                or (ctx.store.item(e["to"]) or {}).get("kind")
            if to_kind and to_kind not in vocab.TAKEN_FOR_REASONS:
                problems.append(Problem(where, f'taken_for points at the reason, which is a finding, diagnosis or '
                                               f'allergy, not a {to_kind}: point it at the condition the person names '
                                               f'(create it if needed), or leave the edge out'))
    return clean, problems, drops


# --- apply: the final write -----------------------------------------------------------------------------------------
def _evidence_ok(evidence: list[dict], ctx: Context) -> list[dict]:
    return [e for e in evidence if (t := ctx.conv.turn(e["message_id"])) and t.role == "user"
            and t.id not in ctx.context_only and quote_in(e["quote"], t.text)]


_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _model_day(value, said: str, planned: bool) -> str | None:
    """The model's own date, accepted only if it is a real ISO day and not after the day said (unless planned)."""
    if not isinstance(value, str) or not _ISO.match(value.strip()):
        return None
    try:
        import datetime as _dt
        _dt.date.fromisoformat(value.strip())
    except ValueError:
        return None
    return value.strip() if planned or value.strip() <= said else None


def _date_fields(m: dict, ctx: Context) -> dict:
    """CAPTURE §6.6: code resolves the phrase; the model's own reading is the fallback; provenance says which."""
    said = ctx.said_on(m["evidence"])
    planned = m["state"] == "planned"
    r = dates.resolve(m.get("date_text"), said, planned=planned)
    date, date_by = r.date, "code" if r.date else None
    end, end_by = r.expected_end, "code" if r.expected_end else None
    if date is None and m.get("date_text"):
        if d := _model_day(m.get("date"), said, planned):
            date, date_by = d, "model"
            if r.length_days:    # the stated length counts from the start actually used
                import datetime as _dt
                end = (_dt.date.fromisoformat(d) + _dt.timedelta(days=r.length_days - 1)).isoformat()
                end_by = "model"
        ctx.store.log(ctx.conv.person, ctx.conv.id, "date.unresolved", phrase=m["date_text"], said_on=said,
                      model_date=m.get("date"))
    if end is None and m.get("date_text"):
        if e := _model_day(m.get("expected_end"), "9999-12-31", True):
            end, end_by = e, "model"
    if date is None and not m.get("date_text") and m.get("ongoing"):
        date, date_by = said, "code"     # no phrase, still true when said: dated the day it was said
    return {"date": date, "date_by": date_by, "date_text": m.get("date_text"), "expected_end": end, "end_by": end_by}


def _write_evidence(store: Store, owner: str, kind: str, evidence: list[dict], ctx: Context) -> None:
    for e in evidence:
        t = ctx.conv.turn(e["message_id"])
        short = t is not None and len(t.text.split()) <= 6
        store.add_evidence(owner, kind, SOURCE_CONVERSATION, e["quote"], message=f'{ctx.conv.id}/{e["message_id"]}',
                           said_on=t.said_on if t else None,
                           question=ctx.conv.question_before(e["message_id"]) if short else None)


def _out_of_place(kind: str | None, m: dict) -> list[str]:
    """ONTOLOGY §4: only a measurement has a value (and unit), only a medication a dose."""
    return [f for f, only in (("value", "measurement"), ("dose", "medication"))
            if m.get(f) not in (None, "") and kind and kind != only]


def _write_mention(store: Store, item_id: str, m: dict, ev: list[dict], joined_by: str, ctx: Context) -> str:
    if bad := _out_of_place((store.item(item_id) or {}).get("kind"), m):
        m = {**m, **{f: None for f in bad}, **({"unit": None} if "value" in bad else {})}
    mid = store.add_mention(item_id, m["state"], "patient", joined_by, ongoing=m.get("ongoing"), dose=m.get("dose"),
                            value=None if m.get("value") is None else str(m["value"]), unit=m.get("unit"),
                            note=m.get("note"), reported_source=m.get("reported_source"), conversation=ctx.conv.id,
                            **_date_fields({**m, "evidence": ev}, ctx))
    _write_evidence(store, mid, "mention", ev, ctx)
    return mid


def _missing_reading(kind: str, m: dict) -> bool:
    """ONTOLOGY §3: a measurement mention needs a reading."""
    return kind == "measurement" and m.get("state") == "present" and m.get("value") in (None, "")


def _private_content(clean: dict, ctx: Context) -> list[Problem]:
    """Titles and notes reach every requester who may see the item: the decision model checks them for names,
    places, life events and other people's health (notecheck.py). The `where` names the field, so code can drop a
    note still flagged after the retry."""
    if ctx.gate is None:
        return []
    from remembrane import notecheck
    titles = {it["ref"]: it["title"] for it in clean["new_items"]}
    out = []
    for it in clean["new_items"]:
        if found := notecheck.flags(ctx.gate, "title", it["title"]):
            out.append(Problem(f'new_items[{it["ref"]}].title', notecheck.message("title", it["title"], found)))
    for i, m in enumerate(clean["mentions"]):
        title = titles.get(m["item"]) or (ctx.store.item(m["item"]) or {}).get("title")
        if m.get("note") and (found := notecheck.flags(ctx.gate, "note", m["note"], title)):
            out.append(Problem(f"mentions[{i}].note", notecheck.message("note", m["note"], found)))
    for i, e in enumerate(clean["edges"]):
        if e.get("note") and (found := notecheck.flags(ctx.gate, "edge_note", e["note"])):
            out.append(Problem(f"edges[{i}].note", notecheck.message("edge_note", e["note"], found)))
    # a sensitive item must carry its sensitive category (ONTOLOGY §8 rule 3); drugs are classified by their ATC code
    for it in clean["new_items"]:
        if it["kind"] in ("medication", "allergy"):
            continue
        notes = [m.get("note") for m in clean["mentions"] if m["item"] == it["ref"]]
        for g, sure in notecheck.sensitive_groups(ctx.gate, it["kind"], it["title"], notes):
            if not set(it.get("categories") or []) & vocab.SENSITIVE_GROUPS[g]:
                cat = notecheck.category_for(g, it["kind"])
                words = g.replace("_", " ")
                out.append(Problem(f'new_items[{it["ref"]}].category{"=" if sure else "?="}{cat}',
                                   f'check whether this {it["kind"]} concerns {words}; if it does, add the category '
                                   f'{cat} as well as its own, so whoever may not see {words} does not see it'))
    return out


def add_sensitive(proposal: dict, problems: list[Problem]) -> list[str]:
    """After the retry: a sensitive category still missing is added by code (it only hides more; like rule 6.5)."""
    import re as _re
    added = []
    for p in problems:
        if m := _re.fullmatch(r"new_items\[(.+)\]\.category=(\w+)", p.where):
            for it in proposal.get("new_items") or []:
                if isinstance(it, dict) and it.get("ref") == m[1]:
                    it["categories"] = list(dict.fromkeys(list(it.get("categories") or []) + [m[2]]))
                    added.append(f"{m[1]}: {m[2]}")
    return added


def strip_private(proposal: dict, problems: list[Problem]) -> list[str]:
    """After the retry: notes still flagged are dropped (the person's words stay in the owner-only evidence); titles
    are kept, since an item can't go without one. Returns what was dropped, for the log."""
    import re as _re
    dropped = []
    for p in problems:
        if m := _re.fullmatch(r"(mentions|edges)\[(\d+)\]\.note", p.where):
            group, i = m[1], int(m[2])
            entries = proposal.get(group) or []
            if i < len(entries) and isinstance(entries[i], dict) and entries[i].get("note"):
                dropped.append(f"{p.where}: {entries[i]['note']!r}")
                entries[i]["note"] = None
    return dropped


def _edge_kind_problem(etype: str, from_kind: str | None, to_kind: str | None) -> str | None:
    """ONTOLOGY §5: what each end of an edge may be. Checked in review (for the retry) and again before writing."""
    if etype == "taken_for" and to_kind and to_kind not in vocab.TAKEN_FOR_REASONS:
        return f"taken_for points at a {to_kind}, not a finding, diagnosis or allergy"
    if etype == "due_to" and from_kind and from_kind not in vocab.DUE_TO_EFFECTS:
        return f"due_to starts from a {from_kind}, which isn't caused by a condition"
    return None


def apply(proposal: dict, ctx: Context) -> Result:
    """Write the proposal (CAPTURE §6.9), with the fallbacks for anything still wrong."""
    store, person = ctx.store, ctx.conv.person
    clean, drops = validate(proposal)
    res = Result(dropped=list(drops))
    existing = _person_items(ctx)
    ref_to_id: dict[str, str] = {}

    # new items, each with its mentions, in its own transaction
    for it in clean["new_items"]:
        ms = [m for m in clean["mentions"] if m["item"] == it["ref"]]
        ms = [(m, ev) for m in ms if (ev := _evidence_ok(m["evidence"], ctx)) and m["state"] in vocab.STATES_BY_KIND[it["kind"]]
              and not _missing_reading(it["kind"], m)]
        if not ms:
            res.dropped.append(f'new_items[{it["ref"]}]: no mention with valid evidence')
            continue
        p, problems = plan_item(it, clean, ctx, existing)
        if any("must be named" in pr.message for pr in problems):
            res.dropped.append(f'new_items[{it["ref"]}]: the drug is not named in the person\'s words')
            continue
        if not p.categories:
            res.dropped.append(f'new_items[{it["ref"]}]: no category')
            continue
        if p.body_site in vocab.SENSITIVE_SITES and not p.categories & {"cond_reproductive", "cond_hiv_sti"}:
            p.categories |= {"cond_reproductive", "cond_hiv_sti"}      # rule 6.5 fallback
            res.notes.append(f'{it["ref"]}: both sensitive categories added (rule 6.5)')
        try:
            with store.transaction():
                if p.join_existing:
                    iid, joined = p.join_existing, "code"
                else:
                    iid = store.add_item(person, p.kind, p.title, p.timescale, body_site=p.body_site, side=p.side,
                                         drug=p.drug, relative=p.relative, onset_age=p.onset_age)
                    store.set_codes(iid, p.codes)
                    store.set_categories(iid, p.categories, p.categories_by)
                    if p.body_site:
                        store.set_label_source(iid, "body_site", "model")
                    if p.kind == "medication":
                        store.set_label_source(iid, "drug", p.drug_by or "unresolved")
                    joined = "new"
                    res.items_created.append(iid)
                for m, ev in ms:
                    res.mentions_written.append(_write_mention(store, iid, m, ev, joined, ctx))
            ref_to_id[it["ref"]] = iid
        except Exception as e:  # noqa: BLE001 - isolation: one failing item never loses the others
            res.dropped.append(f'new_items[{it["ref"]}]: write failed ({e})')

    # mentions on existing items
    refs = {it["ref"] for it in clean["new_items"]}
    for i, m in enumerate(clean["mentions"]):
        if m["item"] in refs:
            continue
        ev = _evidence_ok(m["evidence"], ctx)
        item = store.item(m["item"])
        if not ev or item is None or m["state"] not in vocab.STATES_BY_KIND[item["kind"]] \
                or _missing_reading(item["kind"], m):
            res.dropped.append(f"mentions[{i}]: invalid evidence, item, state or reading")
            continue
        why = identity_problem(m, item, ctx)
        try:
            with store.transaction():
                if why:
                    # a failed identity check makes a new item, never a forced join (CAPTURE §6.7)
                    iid = store.add_item(person, item["kind"], item["title"], item["timescale"],
                                         body_site=m.get("body_site") or item.get("body_site"),
                                         side=m.get("side") or item.get("side"), drug=item.get("drug"),
                                         relative=item.get("relative"), onset_age=item.get("onset_age"))
                    store.set_codes(iid, item["codes"])
                    store.set_categories(iid, item["categories"], item["categories_by"])
                    res.items_created.append(iid)
                    res.notes.append(f"mentions[{i}]: new item instead of joining {item['id']} ({why})")
                    ref_to_id.setdefault(m["item"], iid)
                    res.mentions_written.append(_write_mention(store, iid, m, ev, "new", ctx))
                else:
                    if m.get("body_site") and m["body_site"] in vocab.site_ancestors(m["body_site"]) and \
                            item.get("body_site") in vocab.site_ancestors(m["body_site"])[1:]:
                        store.update_item(item["id"], body_site=m["body_site"])   # a joined item takes the more specific site
                    res.mentions_written.append(_write_mention(store, item["id"], m, ev, "model", ctx))
        except Exception as e:  # noqa: BLE001
            res.dropped.append(f"mentions[{i}]: write failed ({e})")

    # edges last, only when both ends exist and the person's words support them
    for i, e in enumerate(clean["edges"]):
        ev = _evidence_ok(e["evidence"], ctx)
        a = ref_to_id.get(e["from"]) or (e["from"] if store.item(e["from"]) else None)
        b = ref_to_id.get(e["to"]) or (e["to"] if store.item(e["to"]) else None)
        if not ev or not a or not b or a == b:
            res.dropped.append(f"edges[{i}]: no evidence, or an end is missing")
            continue
        if (why := _edge_kind_problem(e["type"], store.item(a)["kind"], store.item(b)["kind"])):
            res.dropped.append(f"edges[{i}]: {why}")
            continue
        with store.transaction():
            eid = store.add_edge(person, a, e["type"], b, "patient", date=ctx.said_on(ev),
                                 reported_source=e.get("reported_source"), note=e.get("note"), conversation=ctx.conv.id)
            _write_evidence(store, eid, "edge", ev, ctx)
        res.edges_written.append(eid)

    store.log(person, ctx.conv.id, "capture.apply", created=len(res.items_created), mentions=len(res.mentions_written),
              edges=len(res.edges_written), dropped=res.dropped, notes=res.notes,
              not_recorded=clean["not_recorded"])
    return res
