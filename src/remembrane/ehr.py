"""Clinical records (FHIR) into the same items and mentions as conversations (docs/CAPTURE.md §8), asserted by a
clinician.

Code side: every coding kept, categories from codes, statuses, doses, values and dates. Identity with existing items
is by code (the RxNorm ingredient, LOINC, ICD-10-CM), then by the same kind and title.

Model side (§8), when an LLM is given: one call over the new diagnoses adds body site, side and timescale, and says
when a diagnosis is clearly something the person already reported (then the record is folded into that item). Code
checks every answer against the closed lists and the identity guards. Splitting a record that holds separate
conditions is not built (the records seen so far hold one each). Without an LLM, a condition's timescale comes from
its status, labelled `unresolved`, and body sites stay empty.

Clinicians' free-text notes (MedicationRequest.note) are not imported (§8: a later step).
Importing the same record twice changes nothing: a resource already imported (by its id) is skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pathlib import Path

from remembrane import codes, rxnorm, status, vocab

SOURCE = "clinical record"
_SYSTEMS = {"http://hl7.org/fhir/sid/icd-10-cm": "icd10cm", "http://snomed.info/sct": "snomed",
            "http://loinc.org": "loinc", "http://www.nlm.nih.gov/research/umls/rxnorm": "rxnorm"}
_ENDED_CONDITION = {"resolved", "inactive", "remission"}
_ENDED_MED = {"stopped", "completed", "cancelled", "entered-in-error"}
_OTHER = {"diagnosis": "cond_other", "finding": "cond_other", "medication": "med_other", "measurement": "lab_other"}


@dataclass
class ImportResult:
    items_created: list[str] = field(default_factory=list)
    mentions_written: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _codings(concept: dict | None) -> list[tuple[str, str, str]]:
    """Every coding of a CodeableConcept as (system, code, display)."""
    out = []
    for c in (concept or {}).get("coding") or []:
        system = _SYSTEMS.get(c.get("system"), c.get("system") or "")
        if c.get("code"):
            out.append((system, str(c["code"]), c.get("display") or ""))
    return out


def _text(concept: dict | None) -> str:
    concept = concept or {}
    return concept.get("text") or next((c.get("display") for c in concept.get("coding") or [] if c.get("display")), "")


def _status(r: dict) -> str:
    cs = r.get("clinicalStatus")
    return ((cs or {}).get("coding") or [{}])[0].get("code", "") if isinstance(cs, dict) else (r.get("status") or "")


def _day(value: str | None) -> str | None:
    return value[:10] if value else None


def _find(store, person: str, kind: str, title: str, id_codes: list[tuple[str, str]]) -> dict | None:
    """An existing item of this person for the same thing: a shared identifying code, else the same kind and title."""
    for system in ("rxnorm", "loinc", "icd10cm", "snomed"):
        for s, c in id_codes:
            if s == system:
                for it in store.items_with_code(person, s, c):
                    if it["kind"] == kind:
                        return it
    t = title.strip().lower()
    return next((it for it in store.items(person) if it["kind"] == kind and it["title"].strip().lower() == t), None)


def _imported(store, person: str, resource_id: str) -> bool:
    row = store.db.execute(
        "SELECT 1 FROM evidence e JOIN mentions m ON e.owner = m.id JOIN items i ON m.item = i.id "
        "WHERE i.person = ? AND e.source = ? AND e.message = ? LIMIT 1", (person, SOURCE, resource_id)).fetchone()
    return row is not None


def _item(store, res: ImportResult, person: str, kind: str, title: str, timescale: str, timescale_by: str,
          item_codes: list[tuple[str, str]], text_for_codes: str, id_codes: list[tuple[str, str]] | None = None,
          **extra) -> tuple[str, bool]:
    found = _find(store, person, kind, title, item_codes if id_codes is None else id_codes)
    if found:
        store.set_codes(found["id"], item_codes)       # a clinical record adds its codes to the item
        if timescale == "chronic" and timescale_by == "code" and found["timescale"] != "chronic":
            store.update_item(found["id"], timescale="chronic")    # e.g. an active prescription with no end date
            store.set_label_source(found["id"], "timescale", "code")
        cats = codes.from_codes(store.item(found["id"])["codes"], title)
        if cats - found["categories"]:
            store.set_categories(found["id"], found["categories"] | cats, "code")
        return found["id"], False
    iid = store.add_item(person, kind, title, timescale, **extra)
    store.set_codes(iid, item_codes)
    cats = codes.from_codes(item_codes, text_for_codes)
    if kind == "allergy":
        cats = {"allergy"} | (cats & vocab.SENSITIVE_CATEGORIES)
    if kind == "family_history":
        cats |= {"family_history"}
    if cats:
        store.set_categories(iid, cats, "code")
    else:      # no code decides: the kind's "other" category, so the item is never invisible to every requester
        store.set_categories(iid, {_OTHER.get(kind, "cond_other")}, "unresolved")
    store.set_label_source(iid, "timescale", timescale_by)
    res.items_created.append(iid)
    return iid, True


def _mention(store, res: ImportResult, item_id: str, state: str, resource_id: str, quote: str, said_on: str | None,
             new_item: bool, **fields) -> None:
    """`new_item`: the item was created for this mention (joined_by "new"); otherwise code attached it."""
    mid = store.add_mention(item_id, state, "clinician", "new" if new_item else "code", **fields)
    store.add_evidence(mid, "mention", SOURCE, quote, message=resource_id, said_on=said_on)
    res.mentions_written.append(mid)


def provenance(bundle: dict, source: str | list[str] | None = None) -> dict:
    """Where a bundle came from, for the person to see (Sources): the organisations it names (Organization resources,
    Bundle.meta.source, or `source` as given by whoever sends it), its export date (Bundle.timestamp or
    meta.lastUpdated) and the span of its entries' dates. Only what the file or the sender says; nothing is guessed."""
    names = [source] if isinstance(source, str) else list(source or [])
    days = []
    for entry in bundle.get("entry") or []:
        r = entry.get("resource") or {}
        if r.get("resourceType") == "Organization" and r.get("name"):
            names.append(r["name"])
        for f in ("onsetDateTime", "recordedDate", "authoredOn", "effectiveDateTime", "issued"):
            if d := _day(r.get(f)):
                days.append(d)
    meta = bundle.get("meta") or {}
    if meta.get("source"):
        names.append(meta["source"])
    return {"from": list(dict.fromkeys(n for n in names if n)),
            "exported": _day(bundle.get("timestamp") or meta.get("lastUpdated")),
            "first_entry": min(days, default=None), "last_entry": max(days, default=None)}


def import_bundle(bundle: dict, person: str, store, llm=None, source: str | list[str] | None = None) -> ImportResult:
    res = ImportResult()
    before = {it["id"] for it in store.items(person)}
    for entry in bundle.get("entry") or []:
        r = entry.get("resource") or {}
        rtype, rid = r.get("resourceType"), r.get("id")
        if rtype == "Patient" or not rid:
            continue
        if _imported(store, person, rid):
            res.skipped.append(rid)
            continue
        handler = _HANDLERS.get(rtype)
        if handler is None:
            res.notes.append(f"{rtype} {rid}: not imported (no mapping yet)")
            continue
        with store.transaction():
            handler(r, person, store, res)
    if llm is not None:
        classify(store, person, [i for i in res.items_created if store.item(i) and store.item(i)["kind"] == "diagnosis"],
                 [i for i in before], llm, res)
    store.log(person, None, "ehr.import", created=len(res.items_created), mentions=len(res.mentions_written),
              skipped=len(res.skipped), notes=res.notes, source=provenance(bundle, source))
    return res


# --- the model step (§8) -----------------------------------------------------------------------------------------
_PROMPT = Path(__file__).parent / "prompts" / "ehr_classify.md"
_SCHEMA = {"type": "object", "properties": {"records": {"type": "array", "items": {"type": "object", "properties": {
    "ref": {"type": "string"}, "body_site": {"type": ["string", "null"]}, "side": {"type": ["string", "null"]},
    "timescale": {"type": ["string", "null"]}, "same_as": {"type": ["string", "null"]}}, "required": ["ref"]}}},
    "required": ["records"]}


def classify(store, person: str, new_ids: list[str], earlier_ids: list[str], llm, res: ImportResult) -> None:
    """Body site, side, timescale and identity beyond codes for new diagnoses; one call; code checks every answer."""
    if not new_ids:
        return
    refs = {f"r{i + 1}": iid for i, iid in enumerate(new_ids)}
    lines = []
    for ref, iid in refs.items():
        it, ms = store.item(iid), store.mentions(iid)
        st = "resolved" if any(m["state"] == "ended" for m in ms) else "active"
        cods = ", ".join(f"{s} {c}" for s, c in it["codes"]) or "-"
        lines.append(f"{ref} · {it['title']} · {cods} · {st} · onset {ms[0]['date'] if ms else 'unknown'}")
    as_of = max((m["date"] or "" for i in new_ids for m in store.mentions(i)), default="") or "9999-12-31"
    cands = {}
    for iid in earlier_ids:
        it = store.item(iid)
        if it and it["kind"] in ("finding", "diagnosis"):
            st = status.derive(it, store.mentions(iid), as_of)
            site = "/".join(x for x in (it.get("body_site"), it.get("side")) if x) or "-"
            lines_c = f"{iid} · {it['kind']} · {it['title']} · {site} · last news {st.last_news or 'unknown'}"
            cands[iid] = (it, lines_c)
    system = _PROMPT.read_text(encoding="utf-8").format(body_sites=", ".join(vocab.BODY_SITES))
    user = ("RECORDS\n" + "\n".join(lines) + "\n\nCANDIDATES\n"
            + ("\n".join(c[1] for c in cands.values()) or "(none)"))
    try:
        reply = llm.json(system, user, _SCHEMA, max_tokens=2000, tag="ehr.classify")["data"]
    except Exception as e:  # noqa: BLE001 - the code-side import stands without the model step
        res.notes.append(f"model step failed ({type(e).__name__}); body sites and timescales left to code")
        return
    for r in reply.get("records") or []:
        iid = refs.get(r.get("ref"))
        it = store.item(iid) if iid else None
        if not it:
            continue
        site = r.get("body_site") if r.get("body_site") in vocab.BODY_SITES else None
        side = r.get("side") if r.get("side") in vocab.SIDES else None
        fields = {}
        if site and site != "none":
            fields["body_site"] = site
        if side and site not in (None, "none", "whole_body"):
            fields["side"] = side
        if r.get("timescale") in vocab.TIMESCALES:
            fields["timescale"] = r["timescale"]
        with store.transaction():
            if fields:
                store.update_item(iid, **fields)
                if "body_site" in fields:
                    store.set_label_source(iid, "body_site", "model")
                if "timescale" in fields:
                    store.set_label_source(iid, "timescale", "model")
                if fields.get("body_site") in vocab.SENSITIVE_SITES and \
                        not it["categories"] & {"cond_reproductive", "cond_hiv_sti"}:       # rule 6.5
                    store.set_categories(iid, it["categories"] | {"cond_reproductive", "cond_hiv_sti"}, "code")
            target = r.get("same_as")
            if target in cands:
                other = cands[target][0]
                new = store.item(iid)
                if vocab.sides_clash(new.get("side"), other.get("side")) or \
                        not vocab.sites_compatible(new.get("body_site"), other.get("body_site")):
                    res.notes.append(f"{new['title']}: not joined to {other['title']} (body site or side differs)")
                    continue
                moved = [m["id"] for m in store.mentions(iid)]
                store.merge_item(iid, target)
                store.db.executemany("UPDATE mentions SET joined_by = 'model' WHERE id = ?", [(m,) for m in moved])
                if new.get("body_site") and not other.get("body_site"):
                    store.update_item(target, body_site=new["body_site"], side=new.get("side"))
                res.items_created.remove(iid)
                res.notes.append(f"{new['title']}: joined to {other['title']} (model)")


def _condition(r, person, store, res):
    cods = _codings(r.get("code"))
    title = _text(r.get("code"))
    status = _status(r)
    timescale = "weeks" if status in _ENDED_CONDITION else "chronic"     # until the model step (§8) decides
    item_codes = [(s, c) for s, c, _ in cods]
    iid, new = _item(store, res, person, "diagnosis", title, timescale, "unresolved", item_codes, title)
    onset = _day(r.get("onsetDateTime")) or _day(r.get("recordedDate"))
    _mention(store, res, iid, "present", r["id"], title, onset, new, date=onset)
    if status in _ENDED_CONDITION:
        end = _day(r.get("abatementDateTime"))
        _mention(store, res, iid, "ended", r["id"], f"{title} ({status})", end or onset, False, date=end)


def _medication(r, person, store, res):
    concept = r.get("medicationCodeableConcept")
    display = _text(concept)
    cods = _codings(concept)
    product = next((c for s, c, _ in cods if s == "rxnorm"), None)
    info = rxnorm.product_info(product, display) if product else {"ingredients": [], "atc": []}
    atc = sorted({a["id"] for a in info.get("atc") or []})
    dose = "; ".join(d.get("text", "") for d in r.get("dosageInstruction") or [] if d.get("text")) or None
    status = r.get("status") or ""
    authored = _day(r.get("authoredOn"))
    end = _day(((r.get("dispenseRequest") or {}).get("validityPeriod") or {}).get("end"))
    timescale = "chronic" if status == "active" and not end else "weeks"
    ingredients = info.get("ingredients") or [{"rxcui": None, "name": display}]
    if not info.get("ingredients"):
        res.notes.append(f"MedicationRequest {r['id']}: no ingredient found for {display!r}; kept as written")
    for ing in ingredients:          # a combination product is one item per ingredient (ONTOLOGY §3)
        item_codes = [(s, c) for s, c, _ in cods] + ([("rxnorm", ing["rxcui"])] if ing["rxcui"] else []) \
            + [("atc", a) for a in atc]
        iid, new = _item(store, res, person, "medication", ing["name"], timescale, "code", item_codes, display,
                         id_codes=[("rxnorm", ing["rxcui"])] if ing["rxcui"] else [], drug=ing["rxcui"])
        if new:
            store.set_label_source(iid, "drug", "code" if ing["rxcui"] else "unresolved")
        _mention(store, res, iid, "present", r["id"], display, authored, new, date=authored, dose=dose,
                 expected_end=end)
        if status in _ENDED_MED:
            _mention(store, res, iid, "ended", r["id"], f"{display} ({status})", end or authored, False, date=end)


def _observation(r, person, store, res):
    cods = _codings(r.get("code"))
    title = _text(r.get("code"))
    q = r.get("valueQuantity") or {}
    value = q.get("value") if q else (r.get("valueString") or _text(r.get("valueCodeableConcept")) or None)
    unit = q.get("unit") if q else None
    item_codes = [(s, c) for s, c, _ in cods]
    iid, new = _item(store, res, person, "measurement", title, "weeks", "code", item_codes, title)
    day = _day(r.get("effectiveDateTime")) or _day(r.get("issued"))
    _mention(store, res, iid, "present", r["id"], title, day, new, date=day,
             value=None if value is None else str(value), unit=unit)


def _allergy(r, person, store, res):
    cods = _codings(r.get("code"))
    title = _text(r.get("code"))
    reaction = "; ".join(_text(m) for rx in r.get("reaction") or [] for m in rx.get("manifestation") or [] if _text(m))
    item_codes = [(s, c) for s, c, _ in cods]
    iid, new = _item(store, res, person, "allergy", title, "chronic", "code", item_codes, title)
    day = _day(r.get("recordedDate"))
    _mention(store, res, iid, "present", r["id"], title, day, new, date=day, note=reaction or None)
    if _status(r) in ("resolved", "inactive"):
        _mention(store, res, iid, "ended", r["id"], f"{title} ({_status(r)})", day, False)


def _family(r, person, store, res):
    relative = _text(r.get("relationship")) or None
    for cond in r.get("condition") or []:
        cods = _codings(cond.get("code"))
        title = _text(cond.get("code"))
        age = (cond.get("onsetAge") or {}).get("value")
        item_codes = [(s, c) for s, c, _ in cods]
        iid = store.add_item(person, "family_history", title, "chronic", relative=relative, onset_age=age)
        store.set_codes(iid, item_codes)
        store.set_categories(iid, codes.from_codes(item_codes, title) | {"family_history"}, "code")
        res.items_created.append(iid)
        day = _day(r.get("date"))
        _mention(store, res, iid, "present", r["id"], f"{relative}: {title}", day, True, date=day)


_HANDLERS = {"Condition": _condition, "MedicationRequest": _medication, "MedicationStatement": _medication,
             "Observation": _observation, "AllergyIntolerance": _allergy, "FamilyMemberHistory": _family}
