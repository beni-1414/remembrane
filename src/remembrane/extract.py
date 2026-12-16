"""Stage 2 of capture (docs/CAPTURE.md §5): one LLM proposes items, mentions and edges; code checks and writes them.

Flow per excerpt: build the prompt (instructions + the ontology's lists, cached) → the model answers, or asks for
more (turns, an item's history, a search) and answers in a second round → code reviews the proposal → one retry with
the problems as feedback → `capture.apply` writes it.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path

from remembrane import capture, status, vocab
from remembrane.capture import Context, Conversation
from remembrane.llm import LLM

PROMPT = Path(__file__).resolve().parent / "prompts" / "extract.md"

CATEGORY_HINTS = {
    "cond_infection": "infections (flu, COVID-19, cellulitis), not HIV or STIs", "cond_cancer": "cancers and tumours",
    "cond_blood_immune": "blood and immune (anaemia, iron deficiency)",
    "cond_diabetes_glucose": "diabetes, prediabetes, high or low blood sugar", "cond_thyroid": "thyroid",
    "cond_endocrine_metabolic": "other endocrine and metabolic (cholesterol, obesity, vitamin deficiency)",
    "cond_mental_health": "mental health: anxiety, depression, panic attacks, eating disorders, ADHD",
    "cond_substance_use": "alcohol or drug use problems, misuse of medicines",
    "cond_neuro": "nervous system (migraine, numbness, tingling, seizures, concussion)",
    "cond_sleep": "sleep disorders (insomnia, sleep apnoea)", "cond_eye_ear": "eye and ear",
    "cond_circulatory": "heart and circulation (blood pressure, palpitations, chest pain of cardiac kind)",
    "cond_respiratory": "lungs and airways (asthma, cough, sore throat, runny nose)",
    "cond_digestive_liver": "digestive system and liver (heartburn, stomach pain, diarrhoea, vomiting)",
    "cond_skin": "skin (rashes, eczema, psoriasis)",
    "cond_musculoskeletal": "muscles, joints, tendons, back (joint pain, tendinopathy, sciatica)",
    "cond_kidney_urinary": "kidney and urinary tract (burning when peeing, UTI)",
    "cond_reproductive": "reproductive health: pregnancy, menstrual cycle, menopause, contraception, erectile function, breast findings (lumps, pain, discharge)",
    "cond_hiv_sti": "HIV and sexually transmitted infections", "cond_injury": "injuries: sprains, strains, fractures, cuts",
    "cond_symptom_general": "general symptoms with no clear organ system (fatigue, fever, dizziness)",
    "cond_other": "any other condition",
    "med_cardiovascular": "heart and blood pressure drugs, statins, diuretics",
    "med_antithrombotic": "anticoagulants and antiplatelets", "med_diabetes": "diabetes drugs and insulin",
    "med_respiratory": "inhalers and asthma drugs", "med_pain_nsaid": "painkillers and NSAIDs",
    "med_musculoskeletal_other": "gout drugs, muscle relaxants, bone drugs", "med_corticosteroid": "systemic steroids",
    "med_thyroid": "thyroid drugs", "med_gi": "stomach and gut drugs (antacids, anti-nausea, laxatives)",
    "med_antiinfective": "antibiotics, antifungals, antivirals other than HIV", "med_hiv": "HIV treatment or PrEP",
    "med_psychiatric": "antidepressants, anxiolytics, sleeping pills, antipsychotics, ADHD drugs",
    "med_substance_use": "drugs for addiction (buprenorphine, naltrexone)",
    "med_sex_hormones": "sex hormones, contraceptives, HRT, erectile dysfunction drugs",
    "med_neuro_other": "migraine, epilepsy and other nervous-system drugs",
    "med_supplement": "vitamins, minerals, supplements", "med_other": "any other medicine",
    "lab_kidney": "eGFR, creatinine, potassium", "lab_glucose": "HbA1c, glucose", "lab_lipids": "cholesterol panel",
    "lab_thyroid": "TSH, T4", "lab_blood_count": "haemoglobin, platelets, ferritin, B12",
    "lab_liver": "ALT, AST, bilirubin", "lab_coagulation": "INR", "lab_hiv": "HIV and STI tests",
    "lab_substance_use": "drug screens, alcohol tests", "lab_reproductive": "pregnancy tests, hCG",
    "lab_mental_health": "lithium and similar drug levels", "lab_other": "any other test",
    "vitals": "blood pressure, heart rate, weight, temperature, oxygen",
    "life_sleep": "sleep", "life_exercise": "training, activity", "life_food": "meals, diet, food",
    "life_mood": "mood and stress", "life_alcohol_tobacco": "drinking, smoking, vaping (not a disorder)",
    "life_other": "other habits", "allergy": "allergies and intolerances",
    "care_contact": "visits, procedures, referrals, clinicians' instructions",
    "family_history": "a relative's condition (always add this to family_history items)",
}

KIND_HINTS = {
    "finding": "a symptom or sign", "diagnosis": "a named condition, diagnosed or reported",
    "medication": "one drug", "measurement": "one test or vital, with the reading the person gives (a number, or a result such as positive); a condition stated without a reading (\"my readings were high\") is a finding",
    "allergy": "an allergy or intolerance", "lifestyle": "a habit the person keeps (sleep schedule, exercise, diet, alcohol, tobacco), or their mood and stress; a problem with sleep, eating or energy is a finding",
    "exposure": "something specific the person came into contact with (a meal, a substance, an ill person)",
    "care_event": "a visit, procedure, test, referral, or a clinician's instruction",
    "family_history": "a relative's condition, as the person's own risk",
}

_STR = {"type": ["string", "null"]}
_EVIDENCE = {"type": "array", "items": {"type": "object", "properties": {"message_id": {"type": "string"},
                                                                         "quote": {"type": "string"}},
                                        "required": ["message_id", "quote"]}}
SCHEMA = {"type": "object", "properties": {
    "requests": {"type": "array", "items": {"type": "object", "properties": {
        "turns": {"type": "array", "items": {"type": "string"}}, "item": {"type": "string"},
        "search": {"type": "string"}}}},
    "new_items": {"type": "array", "items": {"type": "object", "properties": {
        "ref": {"type": "string"}, "kind": {"type": "string", "enum": list(vocab.KINDS)}, "title": {"type": "string"},
        "body_site": _STR, "side": _STR, "categories": {"type": "array", "items": {"type": "string"}},
        "timescale": _STR, "drug_said": _STR, "drug_candidates": {"type": "array", "items": {"type": "string"}},
        "relative": _STR, "onset_age": {"type": ["integer", "null"]}},
        "required": ["ref", "kind", "title", "categories"]}},
    "mentions": {"type": "array", "items": {"type": "object", "properties": {
        "item": {"type": "string"}, "state": {"type": "string", "enum": list(vocab.STATES)}, "date_text": _STR,
        "date": _STR, "expected_end": _STR,
        "ongoing": {"type": "boolean"}, "dose": _STR, "value": _STR, "unit": _STR, "note": _STR,
        "reported_source": _STR, "linked_by_person": {"type": "boolean"}, "body_site": _STR, "side": _STR,
        "evidence": _EVIDENCE}, "required": ["item", "state", "evidence"]}},
    "edges": {"type": "array", "items": {"type": "object", "properties": {
        "from": {"type": "string"}, "type": {"type": "string", "enum": list(vocab.EDGE_TYPES)}, "to": {"type": "string"},
        "note": _STR, "reported_source": _STR, "evidence": _EVIDENCE}, "required": ["from", "type", "to", "evidence"]}},
    "not_recorded": {"type": "array", "items": {"type": "object", "properties": {
        "message_id": {"type": "string"}, "quote": {"type": "string"},
        "reason": {"type": "string", "enum": list(vocab.NOT_RECORDED_REASONS)}}}}}}


@functools.lru_cache(maxsize=1)
def system_prompt() -> str:
    cats = "\n".join(f"- {c}: {CATEGORY_HINTS.get(c, '')}" for c in vocab.CATEGORIES)
    kinds = "; ".join(f"{k} ({v})" for k, v in KIND_HINTS.items())
    sites = ", ".join(s for s in vocab.BODY_SITES)
    return PROMPT.read_text(encoding="utf-8").format(categories=cats, kinds=kinds, body_sites=sites)


# --- what the model sees ---------------------------------------------------------------------------------------------
def candidate_items(store, person: str, as_of: str) -> list[tuple[dict, status.Status]]:
    """Candidates (CAPTURE §5): active, contested and planned items; quiet and recorded items (measurements, care
    events that happened) with news in the last year; and chronic items. Resolved and stopped items are left out."""
    out = []
    for it in store.items(person):
        st = status.derive(it, store.mentions(it["id"]), as_of)
        recent = (st.last_news or "") >= _days_before(as_of, 365)
        if st.status in ("active", "contested", "planned") or (st.status in ("status unknown", "recorded") and recent) \
                or (it["timescale"] == "chronic" and st.status not in ("resolved", "stopped")):
            out.append((it, st))
    return out


def _days_before(day: str, n: int) -> str:
    import datetime as dt
    return (dt.date.fromisoformat(day[:10]) - dt.timedelta(days=n)).isoformat()


def render_item(it: dict, st: status.Status) -> str:
    site = "/".join(x for x in (it.get("body_site"), it.get("side")) if x) or "-"
    drug = f" · drug: {it['title']}" if it["kind"] == "medication" else ""
    return (f"{it['id']} · {it['kind']} · {it['title']} · {site} · {it['timescale']} · {st.status} · "
            f"last news {st.last_news or 'unknown'}{drug}" + (f" · latest: {st.latest}" if st.latest else ""))


def render_turns(turns: list, context_only: frozenset[str] = frozenset()) -> str:
    """Turns as the extractor reads them; strings pass through (omitted-stretch markers), and turns captured before
    are marked as context."""
    out = []
    for t in turns:
        if isinstance(t, str):
            out.append(t)
            continue
        ctx = " (captured before; context only)" if t.id in context_only else ""
        out.append(f"[{t.id}] {'USER' if t.role == 'user' else 'AGENT'} ({t.said_on[:10]}){ctx}: {t.text}")
    return "\n".join(out)


def _user_message(cands: list[tuple[dict, status.Status]], excerpt: str, extra: str = "") -> str:
    lines = "\n".join(render_item(i, s) for i, s in cands) or "(none)"
    return f"CANDIDATES\n{lines}\n\nEXCERPT\n{excerpt}" + (f"\n\n{extra}" if extra else "")


def _answer_requests(reqs: list[dict], conv: Conversation, store, person: str, as_of: str) -> tuple[str, set[str]]:
    """Code answers the model's requests (at most one round). Returns the text and any item ids it revealed."""
    parts, revealed = [], set()
    ids = [t.id for t in conv.turns]
    for r in reqs[:5]:
        if r.get("turns"):
            a, b = (r["turns"] + [r["turns"][0]])[:2]
            if a in ids and b in ids:
                i, j = sorted((ids.index(a), ids.index(b)))
                parts.append("MORE TURNS\n" + render_turns(conv.turns[i:j + 1]))
        if r.get("item"):
            it = store.item(r["item"])
            if it and it["person"] == person:
                revealed.add(it["id"])
                hist = "\n".join(f"  {m.get('date') or 'date unknown'} · {m['state']} · {m['asserted_by']}"
                                 f"{' · ' + m['note'] if m.get('note') else ''}" for m in store.mentions(it["id"]))
                parts.append(f"ITEM {render_item(it, status.derive(it, store.mentions(it['id']), as_of))}\n{hist}")
        if r.get("search"):
            words = {w for w in r["search"].lower().split() if len(w) > 2}
            hits = [it for it in store.items(person) if words & set(it["title"].lower().split())][:10]
            revealed |= {it["id"] for it in hits}
            parts.append("SEARCH RESULTS\n" + ("\n".join(render_item(it, status.derive(it, store.mentions(it["id"]), as_of))
                                                         for it in hits) or "(nothing found)"))
    return "\n\n".join(parts) or "(no answer to those requests)", revealed


# --- the run -------------------------------------------------------------------------------------------------------
def _index_like(reply: dict, clean: dict, problems: list) -> list:
    """Problems point at entries of the cleaned proposal; map them to the same entries of the raw reply (validation
    may have dropped malformed ones before them)."""
    out = []
    for p in problems:
        group, rest = p.where.split("[", 1)
        i = int(rest.split("]")[0])
        target = clean[group][i]
        raw = reply.get(group) or []
        j = next((k for k, e in enumerate(raw) if isinstance(e, dict) and e.get("note") == target.get("note")
                  and e.get("item", e.get("from")) == target.get("item", target.get("from"))), None)
        if j is not None:
            out.append(capture.Problem(f"{group}[{j}].note", p.message))
    return out


def extract(conv: Conversation, store, llm: LLM, excerpt_turns: list | None = None,
            context_only: frozenset[str] = frozenset(), gate=None) -> dict:
    """Run extraction on one excerpt and write the result. Returns a record of what happened (for logs and eval).
    `excerpt_turns` may hold omitted-stretch markers (strings); `context_only` are turns captured before."""
    person = conv.person
    as_of = conv.turns[-1].said_on[:10]
    cands = candidate_items(store, person, as_of)
    excerpt = render_turns(excerpt_turns or conv.turns, context_only)
    system = system_prompt()
    user = _user_message(cands, excerpt)
    record = {"conversation": conv.id, "rounds": [], "retried": False}

    reply = llm.json(system, user, SCHEMA, tag="extract")["data"]
    record["rounds"].append(reply)
    candidate_ids = {i["id"] for i, _ in cands}
    if reply.get("requests") and not (reply.get("new_items") or reply.get("mentions")):
        answers, revealed = _answer_requests(reply["requests"], conv, store, person, as_of)
        candidate_ids |= revealed
        user = _user_message(cands, excerpt, f"ANSWERS TO YOUR REQUESTS\n{answers}\n\nNow reply with the record "
                                             f"(no more requests).")
        reply = llm.json(system, user, SCHEMA, tag="extract.round2")["data"]
        record["rounds"].append(reply)

    ctx = Context(store, conv, candidate_ids, context_only, gate)
    _, problems, _ = capture.review(reply, ctx)
    if problems:
        record["retried"] = True
        record["problems"] = [str(p) for p in problems]
        feedback = (f"YOUR PREVIOUS REPLY\n{json.dumps(reply)}\n\nPROBLEMS FOUND BY CODE\n"
                    + "\n".join(f"- {p}" for p in problems)
                    + "\n\nReply again with the full corrected record (all items, mentions and edges, not only the "
                      "fixed ones).")
        reply = llm.json(system, user + "\n\n" + feedback, SCHEMA, tag="extract.retry")["data"]
        record["rounds"].append(reply)
        clean_retry, still, _ = capture.review(reply, ctx)
        record["problems_after_retry"] = [str(p) for p in still]
        # private content still in a note after the retry: the note is dropped (CAPTURE §6.5); titles are kept
        private = [p for p in still if p.where.endswith(".note")]
        if private:
            record["private_notes_dropped"] = capture.strip_private(reply, _index_like(reply, clean_retry, private))
        if added := capture.add_sensitive(reply, [p for p in still if ".category=" in p.where]):
            record["sensitive_categories_added"] = added
        if [p for p in still if p.where.endswith(".title")]:
            ctx.store.log(person, conv.id, "title.private", problems=[str(p) for p in still if p.where.endswith(".title")])
    result = capture.apply(reply, ctx)
    record["final"] = reply
    record["result"] = result.__dict__
    return record
