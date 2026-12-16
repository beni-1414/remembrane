"""Policies as data (docs/POLICIES.md): classes, sensitive groups in the policy, labs following conditions, windows,
the `also` rules, edges, filters, versions, standing restrictions on new copies."""

import pytest

from remembrane import policy
from remembrane.store import Store

P = "maya"
TODAY = "2026-11-21"


def _store():
    s = Store()
    s.add_person(P)
    return s


def _item(s, title, kind, cats, day, timescale="weeks", state="present", by="patient"):
    iid = s.add_item(P, kind, title, timescale)
    s.set_categories(iid, set(cats), "code")
    m = s.add_mention(iid, state, by, "new", date=day)
    s.add_evidence(m, "mention", "conversation", "…", said_on=day)
    return iid


def _scope(s, pid, as_of=TODAY, **change):
    """The scope of the person's policy, or of a draft of it with `change` applied (not saved)."""
    p = s.policy(P, pid)
    return policy.Scope({**p, **change} if change else p, s, P, as_of)


def _titles(scope):
    return {it["title"] for it in scope.items()}


def test_templates_are_valid_and_wildcards_expand():
    for pid, p in policy.templates().items():
        assert policy.validate(p) == [], pid
    assert "cond_mental_health" in policy.expand(["cond_*"]) and "med_hiv" not in policy.expand(["cond_*"])
    assert policy.validate({"id": "x", "class": "friendly", "categories": ["cond_nope"]}) == [
        "class: one of owner, clinical, non_clinical, none", "categories: unknown category 'cond_nope'"]


def test_non_clinical_never_sees_sensitive_groups_unless_its_policy_allows_them():
    s = _store()
    _item(s, "Back strain", "finding", ["cond_musculoskeletal"], "2026-11-10")
    _item(s, "Depression", "diagnosis", ["cond_mental_health"], "2026-01-01", "chronic")
    _item(s, "Sertraline", "medication", ["med_psychiatric"], "2026-01-01", "chronic")
    assert _titles(_scope(s, "fitness")) == {"Back strain"}
    assert {"Depression", "Sertraline"} <= _titles(_scope(s, "fitness", sensitive=["mental_health"]))
    one = _scope(s, "nutrition", sensitive=["cond_mental_health"])        # a single sensitive category
    assert "Depression" in _titles(one) and "Sertraline" not in _titles(one)
    assert "Depression" not in _titles(_scope(s, "fitness"))           # one policy's choice is not another's


def test_allowing_a_group_then_taking_it_away_restores_the_policy():
    s = _store()
    fit = s.policy(P, "fitness")
    on = policy.with_groups(fit, {"mental_health"})
    assert on["sensitive"] == ["mental_health"] and "cond_mental_health" in on["categories"]
    off = policy.with_groups(on, set())
    assert off["sensitive"] == [] and policy.effective_categories(off) == policy.effective_categories(fit)


def test_clinical_sees_sensitive_except_opt_outs_and_substance_use_without_consent():
    s = _store()
    _item(s, "Depression", "diagnosis", ["cond_mental_health"], "2026-01-01", "chronic")
    _item(s, "Alcohol use disorder", "diagnosis", ["cond_substance_use"], "2026-01-01", "chronic")
    sc = _scope(s, "intake")
    assert _titles(sc) == {"Depression"} and sc.withheld_line() is None
    default = policy.sensitive_list(s.policy(P, "intake"))
    opted = _scope(s, "intake", sensitive=[g for g in default if g != "mental_health"])
    assert _titles(opted) == set() and opted.withheld_line() == policy.WITHHELD_LINE
    assert "Alcohol use disorder" in _titles(_scope(s, "intake", sensitive=default + ["substance_use"]))
    assert _scope(s, "fitness").withheld_line() is None           # non-clinical: nothing hints


def test_labs_follow_the_condition_they_monitor():
    s = _store()
    _item(s, "TSH", "measurement", ["lab_thyroid"], "2026-10-01")
    _item(s, "HbA1c", "measurement", ["lab_glucose"], "2026-10-01")
    assert _titles(_scope(s, "nutrition")) == {"TSH", "HbA1c"}      # cond_thyroid and cond_diabetes_glucose in scope
    assert _titles(_scope(s, "fitness")) == {"HbA1c"}


def test_windows_limit_lifestyle_entries_to_recent_news():
    s = _store()
    _item(s, "Running", "lifestyle", ["life_exercise"], "2026-11-15", "months")
    _item(s, "Swimming", "lifestyle", ["life_exercise"], "2026-09-01", "months")
    assert _titles(_scope(s, "fitness")) == {"Running"}
    assert _titles(_scope(s, "intake")) == {"Running"}


def test_a_coach_sees_passing_symptoms_but_not_chronic_problems_outside_its_categories():
    s = _store()
    _item(s, "Stomach bug", "finding", ["cond_digestive_liver"], "2026-11-18")
    _item(s, "Old rash", "finding", ["cond_skin"], "2026-08-01")
    _item(s, "Thrush", "finding", ["cond_reproductive"], "2026-11-19")
    assert _titles(_scope(s, "fitness")) == {"Stomach bug"}
    _item(s, "Crohn's disease", "diagnosis", ["cond_digestive_liver"], "2020-01-01", "chronic")
    assert _titles(_scope(s, "fitness")) == set()                    # part of an ongoing condition


def test_a_pharmacy_sees_side_effects_of_any_drug_and_edges_need_both_ends():
    s = _store()
    burn = _item(s, "Stomach burning", "finding", ["cond_digestive_liver"], "2026-11-15")
    rash = _item(s, "Rash", "finding", ["cond_skin"], "2026-11-15")
    ibu = _item(s, "ibuprofen", "medication", ["med_pain_nsaid"], "2026-11-01")
    back = _item(s, "Back strain", "finding", ["cond_musculoskeletal"], "2026-11-01")
    s.add_edge(P, rash, "due_to", ibu, "patient", date="2026-11-15")
    s.add_edge(P, ibu, "taken_for", back, "patient", date="2026-11-01")
    sc = _scope(s, "refill")
    assert {"Rash", "ibuprofen", "Stomach burning"} <= _titles(sc) and "Back strain" not in _titles(sc)
    assert [e["type"] for e in sc.edges(ibu)] == ["due_to"]          # taken_for → back strain is out of scope
    assert burn in {it["id"] for it in sc.items()}                   # cond_digestive_liver is in the refill profile


def test_filters_and_classes_owner_and_none():
    s = _store()
    _item(s, "Flu", "diagnosis", ["cond_infection"], "2026-11-17", "days")
    _item(s, "Asthma", "diagnosis", ["cond_respiratory"], "2015-01-01", "chronic")
    _item(s, "Old sprain", "finding", ["cond_injury"], "2026-08-01")
    s.save_policy(P, {"id": "hr_absence", "class": "non_clinical", "categories": ["cond_*"],     # made by the person
                      "filters": {"timescale": "not_chronic", "status": ["active"], "latest_news_within_days": 30}})
    s.save_policy(P, {"id": "blocked", "class": "none", "categories": []})
    assert _titles(_scope(s, "hr_absence")) == {"Flu"}
    assert _titles(_scope(s, "owner")) == {"Flu", "Asthma", "Old sprain"}
    sc = _scope(s, "blocked")
    assert sc.refused and sc.items() == []


def test_nothing_dated_after_the_request_is_in_scope():
    s = _store()
    _item(s, "Knee pain", "finding", ["cond_musculoskeletal"], "2026-11-25")
    assert _titles(_scope(s, "owner")) == set()


def test_policy_versions_are_immutable_and_validated():
    s = _store()
    first = s.policy(P, "fitness")
    assert first["version"] == 1 and s.policy_versions(P, "fitness")[0]["note"].startswith("copied from template")
    edited = {**first, "categories": first["categories"] + ["cond_thyroid"]}
    assert s.save_policy(P, edited, note="my coach may know about my thyroid") == 2
    assert "cond_thyroid" not in s.policy(P, "fitness", version=1)["categories"]
    assert "cond_thyroid" in s.policy(P, "fitness")["categories"]
    with pytest.raises(ValueError, match="unknown category"):
        s.save_policy(P, {**first, "categories": ["cond_typo"]})
    with pytest.raises(ValueError, match="unknown sensitive group"):
        s.save_policy(P, {**first, "sensitive": ["gossip"]})


def test_a_new_clinical_policy_keeps_a_group_taken_out_of_every_clinical_policy():
    s = _store()
    for pid in ("intake", "refill", "therapist"):
        p = s.policy(P, pid)
        s.save_policy(P, {**p, "sensitive": [g for g in policy.sensitive_list(p) if g != "mental_health"]},
                      note="you took away Mental health")
    s.save_policy(P, {**policy.templates()["intake"], "id": "dentist", "name": "Dentist"})   # made by hand: as written
    assert "mental_health" in policy.sensitive_list(s.policy(P, "dentist"))
    s.db.execute("DELETE FROM policy_versions WHERE person = ? AND policy = 'dentist'", (P,))
    new = policy.new_copy(policy.templates()["intake"], [s.policy(P, x) for x in ("intake", "refill", "therapist")])
    assert "mental_health" not in policy.sensitive_list(new)       # her standing wish carries over to a new copy
    assert policy.sensitive_list(policy.new_copy(policy.templates()["fitness"], [])) == []


def test_something_said_later_about_an_earlier_day_is_not_known_before_it_was_said():
    s = _store()
    iid = s.add_item(P, "finding", "Knee pain", "weeks")
    s.set_categories(iid, {"cond_musculoskeletal"}, "code")
    m = s.add_mention(iid, "present", "patient", "new", date="2026-10-01")
    s.add_evidence(m, "mention", "conversation", "my knee hurt at the start of october", said_on="2026-11-01")
    assert _titles(_scope(s, "owner", as_of="2026-10-15")) == set()
    assert _titles(_scope(s, "owner", as_of="2026-11-02")) == {"Knee pain"}


def test_exposures_to_people_go_to_clinical_requesters_only():
    s = _store()
    _item(s, "Partner with the same stomach bug", "exposure", ["cond_digestive_liver"], "2026-11-18", "days")
    _item(s, "Oysters at dinner", "exposure", ["life_food"], "2026-11-18", "days")
    assert _titles(_scope(s, "nutrition")) == {"Oysters at dinner"}
    assert _titles(_scope(s, "intake")) == {"Partner with the same stomach bug", "Oysters at dinner"}
