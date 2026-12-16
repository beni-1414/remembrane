"""A patient's FHIR record (a collection Bundle) from the world's authored ehr.yaml and persona.yaml.

Drug codes are looked up by name in RxNav, because authored RxCUIs can be wrong; the codes used are written next to the
bundle (ehr_codes.json). Resource ids are deterministic (UUIDv5 from the patient and the authored id), so rebuilding a
bundle gives the same file. Used by eval/v4_world.py (`uv run python -m eval.v4_world build`).
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import yaml

from remembrane import rxnorm

RX = "http://www.nlm.nih.gov/research/umls/rxnorm"
SNOMED = "http://snomed.info/sct"
LOINC = "http://loinc.org"
ICD10 = "http://hl7.org/fhir/sid/icd-10-cm"


def _uuid(*parts: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "remembrane-v3/" + "/".join(parts)))


def rxcui_for(name: str, given: str | None) -> tuple[str | None, str]:
    """(rxcui, rxnorm name). Exact-name lookup first; the authored code only if its name matches."""
    try:
        data = rxnorm._get("rxcui_by_name", name, "rxcui.json", {"name": name, "search": 2})
        ids = (data.get("idGroup") or {}).get("rxnormId") or []
        if ids:
            props = rxnorm._get("props", ids[0], f"rxcui/{ids[0]}/properties.json", {})
            return ids[0], (props.get("properties") or {}).get("name") or name
        if given:
            props = rxnorm._get("props", str(given), f"rxcui/{given}/properties.json", {})
            pname = (props.get("properties") or {}).get("name") or ""
            if pname and pname.lower().split()[0] in name.lower():
                return str(given), pname
        approx = rxnorm._get("approx_scd", name, "approximateTerm.json", {"term": name, "maxEntries": 1})
        cands = (approx.get("approximateGroup") or {}).get("candidate") or []
        if cands:
            rid = cands[0]["rxcui"]
            props = rxnorm._get("props", rid, f"rxcui/{rid}/properties.json", {})
            return rid, (props.get("properties") or {}).get("name") or name
    except rxnorm.RxNavUnavailable:
        pass
    return given, name


def build_bundle(slug: str, world: Path) -> dict:
    d = world / slug
    persona = yaml.safe_load((d / "persona.yaml").read_text(encoding="utf-8"))
    ehr = yaml.safe_load((d / "ehr.yaml").read_text(encoding="utf-8"))
    pid = _uuid(slug, "patient")
    first, *rest = persona["name"].split()
    entries = [{"fullUrl": f"urn:uuid:{pid}", "resource": {
        "resourceType": "Patient", "id": pid, "name": [{"given": [first], "family": " ".join(rest)}],
        "birthDate": str(persona["birth_date"]), "gender": persona.get("gender", "unknown")}}]
    ref = {"reference": f"urn:uuid:{pid}"}
    code_log = []
    for c in ehr.get("conditions") or []:
        entries.append({"resource": {
            "resourceType": "Condition", "id": _uuid(slug, c["id"]), "subject": ref,
            "clinicalStatus": {"coding": [{"code": c.get("status", "active")}]},
            "code": {"coding": ([{"system": ICD10, "code": str(c["icd10"]), "display": c["display"]}] if c.get("icd10")
                                else []) + [{"system": SNOMED, "code": str(c.get("snomed") or ""), "display": c["display"]}],
                     "text": c["display"]},
            "onsetDateTime": str(c.get("onset") or "")}})
    for m in ehr.get("medications") or []:
        rxcui, rxname = rxcui_for(m["drug"], m.get("rxcui"))
        code_log.append({"drug": m["drug"], "authored_rxcui": m.get("rxcui"), "rxcui": rxcui, "rxnorm_name": rxname})
        mr = {"resourceType": "MedicationRequest", "id": _uuid(slug, m["id"]), "subject": ref,
              "status": m.get("status", "active"), "intent": "order",
              "medicationCodeableConcept": {"coding": [{"system": RX, "code": str(rxcui or ""), "display": rxname}],
                                            "text": m["drug"]},
              "authoredOn": str(m.get("authored_on") or ""),
              "dosageInstruction": [{"text": m.get("sig") or ""}]}
        if m.get("prescriber"):
            mr["requester"] = {"display": m["prescriber"]}
        if m.get("note"):
            mr["note"] = [{"text": m["note"]}]
        entries.append({"resource": mr})
    for a in ehr.get("allergies") or []:
        code = str(a.get("code") or "")
        system = RX if code.isdigit() and len(code) <= 7 else SNOMED
        if system == RX:
            rid, rname = rxcui_for(a["substance"], code)
            code, display = str(rid or code), a["substance"]
        else:
            display = a["substance"]
        r = {"resourceType": "AllergyIntolerance", "id": _uuid(slug, a["id"]), "patient": ref,
             "clinicalStatus": {"coding": [{"code": a.get("status", "active")}]},
             "category": ["medication"], "criticality": a.get("criticality", "low"),
             "code": {"coding": [{"system": system, "code": code, "display": display}], "text": display},
             "recordedDate": str(a.get("recorded") or "")}
        if a.get("reaction"):
            r["reaction"] = [{"manifestation": [{"coding": [{"display": a["reaction"]}], "text": a["reaction"]}]}]
        entries.append({"resource": r})
    for o in ehr.get("observations") or []:
        r = {"resourceType": "Observation", "id": _uuid(slug, o["id"]), "subject": ref, "status": "final",
             "code": {"coding": [{"system": LOINC, "code": str(o.get("loinc") or ""), "display": o["display"]}],
                      "text": o["display"]},
             "effectiveDateTime": str(o.get("date") or "")}
        v = o.get("value")
        if isinstance(v, str) and "/" in v:
            sys_v, dia_v = v.split("/", 1)
            r["component"] = [
                {"code": {"coding": [{"system": LOINC, "code": "8480-6", "display": "Systolic blood pressure"}]},
                 "valueQuantity": {"value": float(sys_v), "unit": o.get("unit") or "mm[Hg]"}},
                {"code": {"coding": [{"system": LOINC, "code": "8462-4", "display": "Diastolic blood pressure"}]},
                 "valueQuantity": {"value": float(dia_v), "unit": o.get("unit") or "mm[Hg]"}}]
        else:
            try:
                r["valueQuantity"] = {"value": float(v), "unit": o.get("unit") or ""}
            except (TypeError, ValueError):
                r["valueString"] = str(v)
        entries.append({"resource": r})
    bundle = {"resourceType": "Bundle", "type": "collection", "entry": entries}
    (d / "ehr_bundle.json").write_text(json.dumps(bundle, indent=1, sort_keys=True), encoding="utf-8")
    (d / "ehr_codes.json").write_text(json.dumps(code_log, indent=1), encoding="utf-8")
    return bundle
