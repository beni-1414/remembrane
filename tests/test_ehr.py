"""Clinical records into items (CAPTURE §8): codes, statuses, sensitive lab categories, combination products, identity
with what the person already said, and re-import changing nothing. RxNorm answers come from the committed cache."""

from remembrane import ehr, status
from remembrane.capture import Context, Conversation, Turn, apply
from remembrane.store import Store

P = "sam"


def _bundle(*resources):
    return {"resourceType": "Bundle", "entry": [{"resource": r} for r in resources]}


def _cond(rid, icd, text, clinical, onset="2023-05-20"):
    return {"resourceType": "Condition", "id": rid, "onsetDateTime": onset,
            "clinicalStatus": {"coding": [{"code": clinical}]},
            "code": {"coding": [{"system": "http://hl7.org/fhir/sid/icd-10-cm", "code": icd, "display": text}],
                     "text": text}}


def _med(rid, rxcui, text, status_, authored="2026-04-08", dose="1 tablet twice daily"):
    return {"resourceType": "MedicationRequest", "id": rid, "status": status_, "authoredOn": authored,
            "dosageInstruction": [{"text": dose}],
            "note": [{"text": "free text that must not be imported"}],
            "medicationCodeableConcept": {"coding": [{"system": "http://www.nlm.nih.gov/research/umls/rxnorm",
                                                      "code": rxcui, "display": text}], "text": text}}


def _obs(rid, loinc, text, value, unit=None, day="2026-01-20"):
    r = {"resourceType": "Observation", "id": rid, "status": "final", "effectiveDateTime": day,
         "code": {"coding": [{"system": "http://loinc.org", "code": loinc, "display": text}], "text": text}}
    r["valueQuantity"] = {"value": value, "unit": unit}
    return r


def _store():
    s = Store()
    s.add_person(P)
    return s


def test_conditions_medications_and_labs_become_items_with_statuses():
    s = _store()
    ehr.import_bundle(_bundle(_cond("c1", "S93.401A", "Sprain of right ankle", "resolved"),
                              _cond("c2", "E11.9", "Type 2 diabetes mellitus", "active", "2019-02-01"),
                              _med("m1", "198014", "naproxen 500 MG Oral Tablet", "active"),
                              _obs("o1", "4548-4", "Hemoglobin A1c", 7.4, "%")), P, s)
    by = {it["title"]: it for it in s.items(P)}
    st = {t: status.derive(it, s.mentions(it["id"]), "2026-11-21").status for t, it in by.items()}
    assert st["Sprain of right ankle"] == "resolved" and st["Type 2 diabetes mellitus"] == "active"
    assert by["Type 2 diabetes mellitus"]["timescale"] == "chronic"
    assert st["naproxen"] == "active" and by["naproxen"]["categories"] == {"med_pain_nsaid"}
    (m,) = s.mentions(by["naproxen"]["id"])
    assert m["asserted_by"] == "clinician" and m["dose"] == "1 tablet twice daily" and "free text" not in str(m)
    (a1c,) = s.mentions(by["Hemoglobin A1c"]["id"])
    assert a1c["value"] == "7.4" and a1c["unit"] == "%" and by["Hemoglobin A1c"]["categories"] == {"lab_glucose"}


def test_labs_that_reveal_a_sensitive_condition_carry_its_category():
    s = _store()
    ehr.import_bundle(_bundle(_obs("o1", "44261-6", "PHQ-9 total score", 11),
                              _obs("o2", "70274-6", "GAD-7 total score", 9),
                              _obs("o3", "15067-2", "Follitropin [Units/volume] in Serum or Plasma", 6.1, "m[IU]/mL"),
                              _obs("o4", "20150-9", "FEV1", 4.5, "L")), P, s)
    cats = {it["title"]: it["categories"] for it in s.items(P)}
    assert cats["PHQ-9 total score"] == {"lab_mental_health"} and cats["GAD-7 total score"] == {"lab_mental_health"}
    assert cats["Follitropin [Units/volume] in Serum or Plasma"] == {"lab_reproductive"}
    assert cats["FEV1"] == {"lab_other"}        # no code decides: never left without a category


def test_a_combination_product_is_one_item_per_ingredient():
    s = _store()
    ehr.import_bundle(_bundle(_med("m1", "1359861", "budesonide 0.16 MG/ACTUAT / formoterol fumarate 0.0045 MG/ACTUAT",
                                   "active")), P, s)
    assert sorted(it["title"] for it in s.items(P)) == ["budesonide", "formoterol"]


def test_importing_the_same_record_twice_changes_nothing():
    s = _store()
    b = _bundle(_cond("c1", "S93.401A", "Sprain of right ankle", "resolved"), _obs("o1", "4548-4", "Hemoglobin A1c", 7.4))
    ehr.import_bundle(b, P, s)
    before = [(it["id"], len(s.mentions(it["id"]))) for it in s.items(P)]
    again = ehr.import_bundle(b, P, s)
    assert again.items_created == [] and again.mentions_written == [] and len(again.skipped) == 2
    assert [(it["id"], len(s.mentions(it["id"]))) for it in s.items(P)] == before


def test_a_clinical_record_joins_the_drug_the_person_already_mentioned():
    s = _store()
    conv = Conversation(P, "c1", [Turn("m1", "user", "I take naproxen for my shoulder.", "2026-04-01")])
    apply({"new_items": [{"ref": "n1", "kind": "medication", "title": "naproxen", "drug_said": "naproxen",
                          "categories": []}],
           "mentions": [{"item": "n1", "state": "present",
                         "evidence": [{"message_id": "m1", "quote": "I take naproxen"}]}]}, Context(s, conv, set()))
    ehr.import_bundle(_bundle(_med("m1", "198014", "naproxen 500 MG Oral Tablet", "active")), P, s)
    (it,) = s.items(P)
    assert sorted(m["asserted_by"] for m in s.mentions(it["id"])) == ["clinician", "patient"]


class FakeLLM:
    def __init__(self, records):
        self.records, self.users = records, []

    def json(self, system, user, schema=None, *, max_tokens=4000, tag=""):
        self.users.append(user)
        return {"data": {"records": self.records}, "usage": {}, "cached": False}


def _said_shoulder(s, side="right"):
    conv = Conversation(P, "c1", [Turn("m1", "user", f"My {side} shoulder hurts.", "2026-04-01")])
    apply({"new_items": [{"ref": "n1", "kind": "finding", "title": f"{side.title()} shoulder pain", "body_site": "shoulder",
                          "side": side, "categories": ["cond_musculoskeletal"]}],
           "mentions": [{"item": "n1", "state": "present",
                         "evidence": [{"message_id": "m1", "quote": f"My {side} shoulder hurts"}]}]},
          Context(s, conv, set()))
    return s.items(P)[0]["id"]


def test_the_model_step_adds_site_and_timescale_and_joins_what_the_person_said():
    s = _store()
    said = _said_shoulder(s)
    llm = FakeLLM([{"ref": "r1", "body_site": "shoulder", "side": "right", "timescale": "weeks", "same_as": said},
                   {"ref": "r2", "body_site": "none", "side": None, "timescale": "chronic", "same_as": None}])
    ehr.import_bundle(_bundle(_cond("c1", "M25.511", "Pain in right shoulder", "active", "2026-04-08"),
                              _cond("c2", "F41.9", "Anxiety disorder, unspecified", "active", "2026-02-17")), P, s, llm)
    by = {it["title"]: it for it in s.items(P)}
    assert set(by) == {"Right shoulder pain", "Anxiety disorder, unspecified"}
    ms = s.mentions(said)
    assert sorted(m["asserted_by"] for m in ms) == ["clinician", "patient"]
    assert ("icd10cm", "M25.511") in by["Right shoulder pain"]["codes"]
    anx = by["Anxiety disorder, unspecified"]
    assert anx["timescale"] == "chronic" and anx["body_site"] is None and anx["labels_by"]["timescale"] == "model"
    assert "Right shoulder pain" in llm.users[0]


def test_the_model_cannot_join_across_sides():
    s = _store()
    said = _said_shoulder(s, side="left")
    llm = FakeLLM([{"ref": "r1", "body_site": "shoulder", "side": "right", "timescale": "weeks", "same_as": said}])
    res = ehr.import_bundle(_bundle(_cond("c1", "M25.511", "Pain in right shoulder", "active")), P, s, llm)
    assert len(s.items(P)) == 2 and any("side differs" in n for n in res.notes)
