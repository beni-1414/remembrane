"""RxNorm / RxClass terminology with a disk cache and an offline fallback (docs/CAPTURE.md §6.3).

Every RxNav response is cached as JSON under data/rxnav_cache/, so repeated runs are
reproducible and work without the network. When RxNav is unreachable, or offline mode is
on (tests, the simulated outage), lookups fall back to the cache and then to the curated
lexicon in lexicon.yaml. Nothing here invents a code: an unknown name returns None.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
from pathlib import Path

import httpx
import yaml

from remembrane import config

RXNAV = "https://rxnav.nlm.nih.gov/REST"
_offline = os.environ.get("REMEMBRANE_RXNAV_OFFLINE") == "1"
_outage = False  # simulated cold-cache outage: neither network nor cache, lexicon only
LEXICON_PATH = Path(__file__).resolve().parent / "lexicon.yaml"


class RxNavUnavailable(Exception):
    pass


def set_offline(value: bool) -> None:
    """Force cache+lexicon only (used by tests and the simulated RxNav outage)."""
    global _offline
    _offline = value


def is_offline() -> bool:
    return _offline


def set_outage(value: bool) -> None:
    """Simulate RxNav down with a cold cache: only the curated lexicon answers."""
    global _outage
    _outage = value


@functools.lru_cache(maxsize=1)
def lexicon() -> dict:
    return yaml.safe_load(LEXICON_PATH.read_text(encoding="utf-8"))


def _cache_path(kind: str, key: str) -> Path:
    safe = re.sub(r"[^a-z0-9_.-]", "_", key.lower())[:60]
    digest = hashlib.sha1(key.encode()).hexdigest()[:8]
    return config.RXNAV_CACHE_DIR / kind / f"{safe}-{digest}.json"


def _get(kind: str, key: str, path: str, params: dict) -> dict:
    """GET an RxNav endpoint through the disk cache. Raises RxNavUnavailable when offline
    and uncached, or when the network fails."""
    if _outage:
        raise RxNavUnavailable("simulated RxNav outage")
    cp = _cache_path(kind, key)
    if cp.exists():
        return json.loads(cp.read_text(encoding="utf-8"))
    if _offline:
        raise RxNavUnavailable(f"offline and {kind}:{key} not cached")
    try:
        r = httpx.get(f"{RXNAV}/{path}", params=params, timeout=20)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise RxNavUnavailable(str(e)) from e
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(data, sort_keys=True, indent=1), encoding="utf-8")
    return data


def _classes(data: dict, only_min_rxcui: str | None = None, rela: str | None = None) -> list[dict]:
    out = {}
    for c in data.get("rxclassDrugInfoList", {}).get("rxclassDrugInfo", []):
        if only_min_rxcui and c["minConcept"]["rxcui"] != only_min_rxcui:
            continue
        if rela is not None and c.get("rela") != rela:
            continue
        item = c["rxclassMinConceptItem"]
        out[item["classId"]] = item["className"]
    return [{"id": k, "name": v} for k, v in sorted(out.items())]


def _lexicon_drug_by_rxcui(rxcui: str) -> dict | None:
    for name, d in lexicon()["drugs"].items():
        if str(d["rxcui"]) == str(rxcui):
            return {"name": name, **d}
    return None


def _lexicon_drugs_in(text: str) -> list[dict]:
    """Every lexicon drug named in text (combination products name several)."""
    t = text.lower()
    out = []
    for name, d in lexicon()["drugs"].items():
        names = [name, *d.get("aliases", [])]
        if any(re.search(rf"\b{re.escape(n.lower())}\b", t) for n in names):
            out.append({"name": name, **d})
    return out


def _lexicon_drug_by_name(text: str) -> dict | None:
    hits = _lexicon_drugs_in(text)
    return hits[0] if hits else None


def product_info(rxcui: str, display: str = "") -> dict:
    """Ingredients and ATC/VA classes for a prescribable product (or ingredient) rxcui.

    Returns {"rxcui", "ingredients": [{"rxcui","name"}], "atc": [...], "va": [...],
    "source": "rxnav" | "lexicon" | "none"}.
    """
    rxcui = str(rxcui)
    try:
        rel = _get("related", rxcui, f"rxcui/{rxcui}/related.json", {"tty": "IN MIN"})
        ingredients = []
        for g in rel.get("relatedGroup", {}).get("conceptGroup", []):
            if g.get("tty") == "IN":
                ingredients += [{"rxcui": c["rxcui"], "name": c["name"]} for c in g.get("conceptProperties", [])]
        # An ingredient rxcui (no IN relations) is classified at ingredient level below: ATCPROD on an ingredient
        # returns the classes of every product containing it, so omeprazole picked up "platelet aggregation
        # inhibitors" from aspirin/omeprazole and was flagged high-risk (found in the v3 demo dry run).
        # RxNav lists an ingredient as its own IN. (No IN at all is not proof: retired products such as the
        # albuterol inhaler 1360201 have no relations but still carry product classes.)
        is_ingredient = [i["rxcui"] for i in ingredients] == [rxcui]
        atc = [] if is_ingredient else _classes(
            _get("atcprod", rxcui, "rxclass/class/byRxcui.json", {"rxcui": rxcui, "relaSource": "ATCPROD"}))
        va = _classes(
            _get("va", rxcui, "rxclass/class/byRxcui.json", {"rxcui": rxcui, "relaSource": "VA"}),
            rela="has_VAClass",
        )
        if not ingredients:  # rxcui is itself an ingredient
            ing = ingredient_name(rxcui)
            if ing:
                ingredients = [{"rxcui": rxcui, "name": ing}]
        if not ingredients:  # a retired code: RxNav keeps no relations, but its history names the ingredients
            ingredients = history_ingredients(rxcui)
        if not ingredients and display:  # last resort: the ingredient the item's own text names
            ingredients = _ingredients_named_in(display)
        if not atc and ingredients:
            # Ingredient-level ATC from RxClass also lists combination-product classes
            # (amlodipine -> ARB combos), so the curated lexicon wins when it knows the drug.
            for ing in ingredients:
                lex = _lexicon_drug_by_rxcui(ing["rxcui"])
                if lex:
                    atc += [{"id": a[:5], "name": a} for a in lex.get("atc", [])]
                    continue
                data = _get("atc", ing["rxcui"], "rxclass/class/byRxcui.json", {"rxcui": ing["rxcui"], "relaSource": "ATC"})
                atc += _classes(data, only_min_rxcui=ing["rxcui"])
            atc = [{"id": i, "name": n} for i, n in sorted({(a["id"], a["name"]) for a in atc})]
        return {"rxcui": rxcui, "ingredients": ingredients, "atc": atc, "va": va, "source": "rxnav"}
    except RxNavUnavailable:
        by_id = _lexicon_drug_by_rxcui(rxcui)
        hits = [by_id] if by_id else (_lexicon_drugs_in(display) if display else [])
        if hits:
            return {
                "rxcui": rxcui,
                "ingredients": [{"rxcui": str(h["rxcui"]), "name": h["name"]} for h in hits],
                "atc": [{"id": a, "name": a} for h in hits for a in h.get("atc", [])],
                "va": [],
                "source": "lexicon",
            }
        return {"rxcui": rxcui, "ingredients": [], "atc": [], "va": [], "source": "none"}


def history_ingredients(rxcui: str) -> list[dict]:
    """Ingredients of a retired RxNorm code from RxNav's history (`historystatus`): a retired product has no `related`
    relations, so P1's albuterol inhaler 1360201 came back with no ingredient and was never grouped with "Ventolin"
    (found by a teammate, 2026-11-10). [] when unknown or offline."""
    try:
        data = _get("history", str(rxcui), f"rxcui/{rxcui}/historystatus.json", {})
    except RxNavUnavailable:
        return []
    feats = ((data.get("rxcuiStatusHistory") or {}).get("definitionalFeatures") or {}).get("ingredientAndStrength") or []
    out, seen = [], set()
    for f in feats:
        rx, name = f.get("activeIngredientRxcui") or f.get("baseRxcui"), f.get("activeIngredientName") or f.get("baseName")
        if rx and name and rx not in seen:
            seen.add(rx)
            out.append({"rxcui": str(rx), "name": name})
    return out


def _ingredients_named_in(text: str) -> list[dict]:
    """Ingredients named in a product's display text ("budesonide 0.16 MG/ACTUAT / formoterol ..."), from the lexicon
    first, then RxNav's exact name lookup of each part."""
    hits = _lexicon_drugs_in(text)
    if hits:
        return [{"rxcui": str(h["rxcui"]), "name": h["name"]} for h in hits]
    out = []
    for part in re.split(r"\s*/\s*", text.lower()):
        m = re.match(r"^\s*([a-z][a-z -]*?)\s*(?:\d|$)", part)
        if not m:
            continue
        try:
            rx = concept_for(m.group(1))
        except RxNavUnavailable:
            continue
        if rx and ingredient_name(rx):
            out.append({"rxcui": rx, "name": ingredient_name(rx)})
    return out


def ingredient_name(rxcui: str) -> str | None:
    try:
        data = _get("props", str(rxcui), f"rxcui/{rxcui}/properties.json", {})
        props = data.get("properties") or {}
        return props.get("name") if props.get("tty") in ("IN", "PIN", "MIN") else None
    except RxNavUnavailable:
        lex = _lexicon_drug_by_rxcui(rxcui)
        return lex["name"] if lex else None


def approximate_ingredient(term: str) -> dict | None:
    """Resolve a free-text drug name to an ingredient {"rxcui","name","source"} or None.

    Only exact-ish matches are accepted: the RxNav candidate's ingredient name (or a
    lexicon alias) must appear in the term, so a fuzzy hit cannot turn "melatonin" into
    "metoprolol".
    """
    t = term.strip().lower()
    if not t:
        return None
    lex = _lexicon_drug_by_name(t)
    if lex:
        return {"rxcui": str(lex["rxcui"]), "name": lex["name"], "source": "lexicon"}
    try:
        data = _get("approx", t, "approximateTerm.json", {"term": t, "maxEntries": 5})
    except RxNavUnavailable:
        return None
    seen = set()
    for c in data.get("approximateGroup", {}).get("candidate", []) or []:
        rx = c.get("rxcui")
        if not rx or rx in seen:
            continue
        seen.add(rx)
        try:
            info = product_info(rx)
        except RxNavUnavailable:
            continue
        for ing in info["ingredients"]:
            if re.search(rf"\b{re.escape(ing['name'].lower())}\b", t):
                return {"rxcui": ing["rxcui"], "name": ing["name"], "source": "rxnav"}
    return None


def concept_for(term: str) -> str | None:
    """The RxNorm concept a normalised name resolves to (RxNav rxcui?name=&search=2), or None. Exact after RxNorm's
    own normalisation (case, word order, punctuation), never fuzzy."""
    t = re.sub(r"\s+", " ", term.strip().lower())
    if len(t) < 3:
        return None
    data = _get("name2rxcui", t, "rxcui.json", {"name": t, "search": 2})
    ids = (data.get("idGroup") or {}).get("rxnormId") or []
    return str(ids[0]) if ids else None


def ingredients_of(rxcui: str) -> list[dict]:
    """The ingredients ({"rxcui","name"}) of any RxNorm concept: itself if it is an ingredient, else its IN
    relations (brands, products, multi-ingredient concepts)."""
    rel = _get("related", str(rxcui), f"rxcui/{rxcui}/related.json", {"tty": "IN MIN"})
    out = [{"rxcui": c["rxcui"], "name": c["name"]}
           for g in rel.get("relatedGroup", {}).get("conceptGroup", []) if g.get("tty") == "IN"
           for c in g.get("conceptProperties", [])]
    if not out:
        name = ingredient_name(rxcui)
        out = [{"rxcui": str(rxcui), "name": name}] if name else []
    return out


def brand_names(rxcui: str) -> list[str]:
    """RxNorm brand names (BN) related to a concept (a product or an ingredient); [] when unknown or offline."""
    try:
        rel = _get("brands", str(rxcui), f"rxcui/{rxcui}/related.json", {"tty": "BN"})
    except RxNavUnavailable:
        return []
    return sorted({c["name"] for g in rel.get("relatedGroup", {}).get("conceptGroup", []) if g.get("tty") == "BN"
                   for c in g.get("conceptProperties", [])})




def lay_term_classes(text: str) -> list[tuple[str, list[str]]]:
    """Lay terms in the text -> ATC class prefixes, e.g. ("water pill", ["C03"]). Only ever matched against the
    person's own medications (ONTOLOGY rule 6.6: an unnamed drug joins a medication only when exactly one fits)."""
    t = text.lower()
    return [(term, list(p)) for term, p in sorted(lexicon()["lay_terms"].items())
            if re.search(rf"\b{re.escape(term)}s?\b", t)]


def observation_code(name: str) -> dict | None:
    """{"loinc", "display"} for a test or vital named in the text, from the lexicon; None when unknown."""
    n = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower())).strip()
    obs = lexicon()["observations"]
    if n in obs:
        return dict(obs[n])
    for k in sorted(obs, key=len, reverse=True):
        if re.search(rf"\b{re.escape(k)}\b", n):
            return dict(obs[k])
    return None
