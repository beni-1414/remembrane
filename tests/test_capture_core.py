"""The code side of capture (docs/CAPTURE.md §6 and its guarantees, §11), on hand-written extraction proposals."""

from remembrane import status
from remembrane.capture import Context, Conversation, Turn, apply, review
from remembrane.store import Store

P = "sam"


def setup(turns, day="2026-09-15"):
    store = Store()
    store.add_person(P)
    conv = Conversation(P, "c1", [Turn(i, r, t, day) for i, r, t in turns], "test app")
    return store, conv


def ctx(store, conv, candidates=()):
    return Context(store, conv, set(candidates))


def mention(item, state, mid, quote, **kw):
    return {"item": item, "state": state, "evidence": [{"message_id": mid, "quote": quote}], **kw}


# --- guarantees 1 and 2: verbatim evidence from the person's own words ---------------------------------------------
def test_quotes_must_be_verbatim_and_from_the_person():
    store, conv = setup([("m1", "assistant", "Sounds like strep."), ("m2", "user", "My throat is really sore.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "finding", "title": "Sore throat", "body_site": "throat",
                               "categories": ["cond_respiratory"]}],
                "mentions": [mention("n1", "present", "m2", "throat is really sore")]}
    _, problems, _ = review(proposal, ctx(store, conv))
    assert problems == []
    bad = {**proposal, "mentions": [mention("n1", "present", "m1", "Sounds like strep")]}
    _, problems, _ = review(bad, ctx(store, conv))
    assert any("agent's" in p.message for p in problems)
    res = apply(bad, ctx(store, conv))
    assert res.items_created == [] and store.items(P) == []


def test_a_paraphrased_quote_is_rejected():
    store, conv = setup([("m1", "user", "My throat is really sore.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "finding", "title": "Sore throat", "categories": ["cond_respiratory"]}],
                "mentions": [mention("n1", "present", "m1", "my throat hurts")]}
    _, problems, _ = review(proposal, ctx(store, conv))
    assert any("word for word" in p.message for p in problems)


# --- guarantee 4: no edge without the person's words ------------------------------------------------------------------
def test_an_edge_needs_evidence():
    store, conv = setup([("m1", "user", "My stomach burns, I'm pretty sure it's the ibuprofen.")])
    proposal = {
        "new_items": [{"ref": "n1", "kind": "finding", "title": "Burning stomach pain", "body_site": "upper_abdomen",
                       "categories": ["cond_digestive_liver"]},
                      {"ref": "n2", "kind": "medication", "title": "ibuprofen", "drug_said": "ibuprofen",
                       "categories": []}],
        "mentions": [mention("n1", "present", "m1", "My stomach burns", ongoing=True),
                     mention("n2", "present", "m1", "it's the ibuprofen")],
        "edges": [{"from": "n1", "type": "due_to", "to": "n2", "note": "pretty sure", "evidence": []}]}
    _, problems, _ = review(proposal, ctx(store, conv))
    assert any("edge needs" in p.message for p in problems)
    res = apply(proposal, ctx(store, conv))
    assert res.edges_written == [] and len(res.items_created) == 2
    proposal["edges"][0]["evidence"] = [{"message_id": "m1", "quote": "I'm pretty sure it's the ibuprofen"}]
    store2, conv2 = setup([("m1", "user", "My stomach burns, I'm pretty sure it's the ibuprofen.")])
    res = apply(proposal, ctx(store2, conv2))
    assert len(res.edges_written) == 1
    e = store2.edges(P)[0]
    assert (e["type"], e["note"], e["asserted_by"]) == ("due_to", "pretty sure", "patient")


# --- drugs (CAPTURE §6.3) -----------------------------------------------------------------------------------------
def test_a_resolved_drug_takes_its_ingredient_name_and_atc_category():
    store, conv = setup([("m1", "user", "Took an Advil for the headache.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "medication", "title": "Advil", "drug_said": "Advil",
                               "categories": ["med_other"]}],
                "mentions": [mention("n1", "present", "m1", "Took an Advil")]}
    apply(proposal, ctx(store, conv))
    it = store.items(P)[0]
    assert it["title"] == "ibuprofen" and it["categories"] == {"med_pain_nsaid"} and it["categories_by"] == "code"
    assert ("rxnorm", "5640") in it["codes"] and it["labels_by"]["drug"] == "code"


def test_a_new_drug_must_be_named_in_the_persons_words():
    store, conv = setup([("m1", "user", "Started the new pills yesterday.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "medication", "title": "lisinopril", "drug_said": "lisinopril",
                               "categories": ["med_cardiovascular"]}],
                "mentions": [mention("n1", "present", "m1", "Started the new pills yesterday")]}
    _, problems, _ = review(proposal, ctx(store, conv))
    assert any("must be named" in p.message for p in problems)
    assert apply(proposal, ctx(store, conv)).items_created == []


def test_the_same_drug_joins_the_existing_item_by_code():
    store, conv = setup([("m1", "user", "Back on ibuprofen 400 mg.")])
    old = store.add_item(P, "medication", "ibuprofen", "weeks", drug="5640")
    store.set_codes(old, [("rxnorm", "5640"), ("atc", "M01AE")])
    proposal = {"new_items": [{"ref": "n1", "kind": "medication", "title": "ibuprofen", "drug_said": "ibuprofen",
                               "categories": []}],
                "mentions": [mention("n1", "present", "m1", "Back on ibuprofen 400 mg", dose="400 mg")]}
    res = apply(proposal, ctx(store, conv))
    assert res.items_created == [] and len(store.items(P)) == 1
    assert store.mentions(old)[0]["joined_by"] == "code"


def test_an_unnamed_drug_that_fits_a_different_class_is_flagged():
    store, conv = setup([("m1", "user", "I stopped my water pill.")])
    statin = store.add_item(P, "medication", "atorvastatin", "chronic", drug="83367")
    store.set_codes(statin, [("rxnorm", "83367"), ("atc", "C10AA05")])
    proposal = {"mentions": [mention(statin, "ended", "m1", "I stopped my water pill")]}
    _, problems, _ = review(proposal, ctx(store, conv, [statin]))
    assert any("different kind of drug" in p.message for p in problems)


# --- guarantee 5: code categories never removed; sensitive proposals kept ----------------------------------------------
def test_sensitive_categories_from_the_model_are_kept_beside_code_categories():
    store, conv = setup([("m1", "user", "My OB says I have gestational diabetes. My sugar was 142 after breakfast.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "measurement", "title": "Blood glucose",
                               "categories": ["lab_glucose", "cond_reproductive"]}],
                "mentions": [mention("n1", "present", "m1", "My sugar was 142 after breakfast", value="142")]}
    apply(proposal, ctx(store, conv))
    it = store.items(P)[0]
    assert it["categories"] == {"lab_glucose", "cond_reproductive"} and it["categories_by"] == "code"


# --- guarantee 6: sensitive body sites ---------------------------------------------------------------------------------
def test_rule_6_5_asks_then_adds_both_categories():
    store, conv = setup([("m1", "user", "Itchy rash down there since the weekend.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "finding", "title": "Itchy rash", "body_site": "genitals",
                               "categories": ["cond_skin"]}],
                "mentions": [mention("n1", "present", "m1", "Itchy rash down there", date_text="since the weekend",
                                     ongoing=True)]}
    _, problems, _ = review(proposal, ctx(store, conv))
    assert any("cond_reproductive, cond_hiv_sti" in p.message for p in problems)
    res = apply(proposal, ctx(store, conv))
    assert store.items(P)[0]["categories"] == {"cond_skin", "cond_reproductive", "cond_hiv_sti"}
    assert any("rule 6.5" in n for n in res.notes)


# --- guarantee 7: dates come from the phrase ----------------------------------------------------------------------------
def test_dates_come_from_the_phrase_not_the_model():
    store, conv = setup([("m1", "user", "Stopped the metformin about a month ago, years ago I had gout.")], day="2026-06-01")
    proposal = {"new_items": [
        {"ref": "n1", "kind": "medication", "title": "metformin", "drug_said": "metformin", "categories": []},
        {"ref": "n2", "kind": "diagnosis", "title": "Gout", "categories": ["cond_musculoskeletal"]}],
        "mentions": [mention("n1", "ended", "m1", "Stopped the metformin about a month ago", date_text="about a month ago",
                             date="2026-05-30"),
                     mention("n2", "present", "m1", "years ago I had gout", date_text="years ago")]}
    apply(proposal, ctx(store, conv))
    by_title = {it["title"]: store.mentions(it["id"])[0] for it in store.items(P)}
    assert by_title["metformin"]["date"] == "2026-05-02"       # resolved in code; the model's own date is ignored
    assert by_title["Gout"]["date"] is None and by_title["Gout"]["date_text"] == "years ago"


def test_an_ongoing_statement_without_a_phrase_is_dated_the_day_it_was_said():
    store, conv = setup([("m1", "user", "My stomach hurts.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "finding", "title": "Stomach pain", "categories": ["cond_digestive_liver"]}],
                "mentions": [mention("n1", "present", "m1", "My stomach hurts", ongoing=True)]}
    apply(proposal, ctx(store, conv))
    assert store.mentions(store.items(P)[0]["id"])[0]["date"] == "2026-09-15"


# --- guarantee 8: one failure never loses another ------------------------------------------------------------------------
def test_one_bad_entry_never_costs_the_others():
    store, conv = setup([("m1", "user", "My knee hurts and I've been sleeping badly.")])
    proposal = {"new_items": [
        {"ref": "n1", "kind": "finding", "title": "Knee pain", "body_site": "knee", "categories": ["cond_musculoskeletal"]},
        {"ref": "n2", "kind": "not_a_kind", "title": "?"},
        {"ref": "n3", "kind": "lifestyle", "title": "Poor sleep", "categories": ["life_sleep"]}],
        "mentions": [mention("n1", "present", "m1", "My knee hurts"), mention("n2", "present", "m1", "knee"),
                     mention("n3", "present", "m1", "sleeping badly"), {"item": "n1"}]}
    res = apply(proposal, ctx(store, conv))
    assert sorted(it["title"] for it in store.items(P)) == ["Knee pain", "Poor sleep"]
    assert len(res.dropped) >= 2


# --- identity (CAPTURE §6.7) ------------------------------------------------------------------------------------------
def _existing(store, kind, title, timescale, last_day, state="present", **kw):
    iid = store.add_item(P, kind, title, timescale, **kw)
    m = store.add_mention(iid, state, "patient", "new", date=last_day)
    store.add_evidence(m, "mention", "conversation", "…", said_on=last_day)
    return iid


def test_a_present_mention_after_the_window_is_a_new_item_unless_linked():
    store, conv = setup([("m1", "user", "Headache again today.")], day="2026-07-15")
    old = _existing(store, "finding", "Headache", "days", "2026-04-12", body_site="head")
    proposal = {"mentions": [mention(old, "present", "m1", "Headache again today")]}
    res = apply(proposal, ctx(store, conv, [old]))
    assert len(res.items_created) == 1 and "recurrence" in res.notes[0]
    store2, conv2 = setup([("m1", "user", "Headache again today, same kind as the ones in spring.")], day="2026-07-15")
    old2 = _existing(store2, "finding", "Headache", "days", "2026-04-12", body_site="head")
    linked = {"mentions": [mention(old2, "present", "m1", "same kind as the ones in spring", linked_by_person=True)]}
    assert apply(linked, ctx(store2, conv2, [old2])).items_created == []


def test_an_ending_after_the_window_still_joins_the_quiet_item():
    store, conv = setup([("m1", "user", "Knee's totally fine now.")], day="2026-11-14")
    knee = _existing(store, "finding", "Right knee pain", "weeks", "2026-09-01", body_site="knee", side="right")
    res = apply({"mentions": [mention(knee, "ended", "m1", "Knee's totally fine now")]}, ctx(store, conv, [knee]))
    assert res.items_created == []
    st = status.derive(store.item(knee), store.mentions(knee), "2026-11-14")
    assert st.status == "resolved"


def test_clashing_sides_never_join():
    store, conv = setup([("m1", "user", "My left knee hurts.")])
    knee = _existing(store, "finding", "Right knee pain", "weeks", "2026-09-10", body_site="knee", side="right")
    res = apply({"mentions": [mention(knee, "present", "m1", "My left knee hurts", side="left", body_site="knee")]},
                ctx(store, conv, [knee]))
    assert len(res.items_created) == 1 and "sides clash" in res.notes[0]


def test_a_joined_item_takes_the_more_specific_body_site():
    store, conv = setup([("m1", "user", "The leg pain is right in the calf now.")])
    leg = _existing(store, "finding", "Leg pain", "weeks", "2026-09-10", body_site="lower_limb")
    apply({"mentions": [mention(leg, "present", "m1", "right in the calf now", body_site="calf")]}, ctx(store, conv, [leg]))
    assert store.item(leg)["body_site"] == "calf"


# --- guarantees 10 and 11: nothing deleted; trust between sources -------------------------------------------------------
def test_a_patients_stop_never_overrides_a_clinical_record():
    store, conv = setup([("m1", "user", "I stopped my lisinopril.")], day="2026-06-01")
    lis = store.add_item(P, "medication", "lisinopril", "chronic", drug="29046")
    store.set_codes(lis, [("rxnorm", "29046"), ("atc", "C09AA03")])
    store.add_mention(lis, "present", "clinician", "new", date="2025-11-01", dose="10 mg")
    apply({"mentions": [mention(lis, "ended", "m1", "I stopped my lisinopril")]}, ctx(store, conv, [lis]))
    ms = store.mentions(lis)
    assert len(ms) == 2                                                  # nothing deleted
    assert status.derive(store.item(lis), ms, "2026-06-02").status == "contested"
    store.add_mention(lis, "ended", "clinician", "new", date="2026-06-20")   # the record settles it
    assert status.derive(store.item(lis), store.mentions(lis), "2026-06-21").status == "stopped"


def test_adding_is_always_accepted():
    store, _ = setup([])
    drug = store.add_item(P, "medication", "metformin", "chronic")
    store.add_mention(drug, "ended", "clinician", "new", date="2025-01-01")
    store.add_mention(drug, "present", "patient", "model", date="2026-03-01")
    assert status.derive(store.item(drug), store.mentions(drug), "2026-03-02").status == "active"


def test_a_model_made_mention_never_removes():
    store, _ = setup([])
    a = store.add_item(P, "allergy", "penicillin", "chronic")
    store.add_mention(a, "present", "clinician", "new", date="2020-01-01")
    store.add_mention(a, "ended", "model", "model", date="2026-01-01")
    assert status.derive(store.item(a), store.mentions(a), "2026-02-01").status == "active"


# --- status (CAPTURE §9) ------------------------------------------------------------------------------------------------
def test_time_never_ends_an_item():
    store, _ = setup([])
    f = _existing(store, "finding", "Knee pain", "weeks", "2026-09-20")
    assert status.derive(store.item(f), store.mentions(f), "2026-10-01").status == "active"
    assert status.derive(store.item(f), store.mentions(f), "2026-11-21").status == "status unknown"


def test_absent_only_is_absent_and_absent_never_ends():
    store, _ = setup([])
    f = _existing(store, "finding", "Chest pain on exertion", "weeks", "2026-11-02", state="absent")
    assert status.derive(store.item(f), store.mentions(f), "2026-11-03").status == "absent"
    g = _existing(store, "finding", "Numbness", "weeks", "2026-11-01")
    store.add_mention(g, "absent", "patient", "model", date="2026-11-05")
    assert status.derive(store.item(g), store.mentions(g), "2026-11-06").status == "active"


def test_an_unconfirmed_plan_is_shown_as_such():
    store, _ = setup([])
    mri = store.add_item(P, "care_event", "MRI of the shoulder", "weeks")
    store.add_mention(mri, "planned", "patient", "new", date="2026-10-03")
    st = status.derive(store.item(mri), store.mentions(mri), "2026-10-10")
    assert st.status == "planned" and st.overdue_plan


def test_an_expected_end_overrides_the_window():
    store, _ = setup([])
    amox = store.add_item(P, "medication", "amoxicillin", "weeks")
    store.add_mention(amox, "present", "patient", "new", date="2026-07-07", expected_end="2026-07-16")
    assert status.derive(store.item(amox), store.mentions(amox), "2026-07-10").status == "active"
    assert status.derive(store.item(amox), store.mentions(amox), "2026-07-20").status == "status unknown"


def test_an_unknown_drug_asks_the_model_for_other_names_then_stays_unresolved():
    store, conv = setup([("m1", "user", "Took a Nolotil last night for my toothache.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "medication", "title": "Nolotil", "drug_said": "Nolotil",
                               "drug_candidates": ["notarealdrugname"], "categories": ["med_pain_nsaid"]}],
                "mentions": [mention("n1", "present", "m1", "Took a Nolotil last night", date_text="last night")]}
    _, problems, _ = review(proposal, ctx(store, conv))
    assert any("RxNorm" in p.message and "drug_candidates" in p.message for p in problems)
    apply(proposal, ctx(store, conv))
    it = store.items(P)[0]
    assert it["title"] == "Nolotil" and it["labels_by"]["drug"] == "unresolved" and it["categories_by"] == "model"


def test_instead_of_is_a_valid_edge():
    store, conv = setup([("m1", "user", "The new dermatologist thinks it's probably eczema, not psoriasis like the old one said.")])
    pso = store.add_item(P, "diagnosis", "Psoriasis", "chronic", body_site="skin")
    store.set_categories(pso, {"cond_skin"}, "code")
    store.add_mention(pso, "present", "clinician", "new", date="2024-06-01")
    proposal = {"new_items": [{"ref": "n1", "kind": "diagnosis", "title": "Eczema", "body_site": "skin",
                               "categories": ["cond_skin"]}],
                "mentions": [mention("n1", "possible", "m1", "thinks it's probably eczema", reported_source="dermatologist"),
                             mention(pso, "absent", "m1", "not psoriasis like the old one said", note="probably",
                                     reported_source="dermatologist")],
                "edges": [{"from": "n1", "type": "instead_of", "to": pso,
                           "evidence": [{"message_id": "m1", "quote": "probably eczema, not psoriasis"}]}]}
    res = apply(proposal, ctx(store, conv, [pso]))
    assert len(res.edges_written) == 1 and store.edges(P)[0]["type"] == "instead_of"
    assert status.derive(store.item(pso), store.mentions(pso), "2026-09-16").status == "contested"


def test_the_models_date_is_used_only_when_code_cant_read_the_phrase():
    store, conv = setup([("m1", "user", "Started amoxicillin the day before my birthday, for 10 days.")], day="2026-07-08")
    proposal = {"new_items": [{"ref": "n1", "kind": "medication", "title": "amoxicillin", "drug_said": "amoxicillin",
                               "categories": []}],
                "mentions": [mention("n1", "present", "m1", "Started amoxicillin the day before my birthday",
                                     date_text="the day before my birthday, for 10 days", date="2026-07-03",
                                     expected_end="2026-07-12")]}
    apply(proposal, ctx(store, conv))
    m = store.mentions(store.items(P)[0]["id"])[0]
    assert (m["date"], m["date_by"]) == ("2026-07-03", "model")              # code couldn't read "before my birthday"
    assert (m["expected_end"], m["end_by"]) == ("2026-07-12", "model")       # 10 days from the model's start
    assert any(r["event"] == "date.unresolved" for r in store.capture_log("c1"))


def test_code_wins_over_the_models_date_when_it_can_read_the_phrase():
    store, conv = setup([("m1", "user", "Started amoxicillin yesterday, for 10 days.")], day="2026-07-08")
    proposal = {"new_items": [{"ref": "n1", "kind": "medication", "title": "amoxicillin", "drug_said": "amoxicillin",
                               "categories": []}],
                "mentions": [mention("n1", "present", "m1", "Started amoxicillin yesterday",
                                     date_text="yesterday, for 10 days", date="2026-07-01", expected_end="2026-07-30")]}
    apply(proposal, ctx(store, conv))
    m = store.mentions(store.items(P)[0]["id"])[0]
    assert (m["date"], m["date_by"], m["expected_end"], m["end_by"]) == ("2026-07-07", "code", "2026-07-16", "code")


# --- hard cases C11-C20 -------------------------------------------------------------------------------------------
def test_a_value_on_a_finding_is_dropped_and_the_mention_kept():
    store, conv = setup([("m1", "user", "I had two panic attacks this week.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "finding", "title": "Panic attacks",
                               "categories": ["cond_mental_health"]}],
                "mentions": [mention("n1", "present", "m1", "two panic attacks", value="2", note="two episodes")]}
    clean, problems, drops = review(proposal, ctx(store, conv))
    assert any("only a measurement has a value" in p.message for p in problems)
    apply(proposal, ctx(store, conv))
    (it,) = store.items(P)
    (m,) = store.mentions(it["id"])
    assert m["value"] is None and m["note"] == "two episodes"


def test_taken_for_must_point_at_a_reason_not_a_measurement():
    store, conv = setup([("m1", "user", "My doctor doubled my blood pressure pill because my readings were high.")])
    pill = store.add_item(P, "medication", "lisinopril", "chronic")
    proposal = {"new_items": [{"ref": "n1", "kind": "measurement", "title": "Blood pressure", "categories": ["vitals"]}],
                "mentions": [mention("n1", "present", "m1", "my readings were high", value="high"),
                             mention(pill, "present", "m1", "doubled my blood pressure pill", note="dose doubled")],
                "edges": [{"from": pill, "type": "taken_for", "to": "n1",
                           "evidence": [{"message_id": "m1", "quote": "my blood pressure pill"}]}]}
    _, problems, _ = review(proposal, ctx(store, conv, [pill]))
    assert any("taken_for points at the reason" in p.message for p in problems)
    proposal["new_items"][0].update(kind="finding", title="High blood pressure", categories=["cond_circulatory"])
    proposal["mentions"][0].pop("value")
    _, problems, _ = review(proposal, ctx(store, conv, [pill]))
    assert not any("taken_for" in p.message for p in problems)


def test_every_repair_code_makes_goes_back_to_the_model():
    store, conv = setup([("m1", "user", "My knee hurts.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "finding", "title": "Knee pain", "body_site": "kneecap",
                               "categories": ["cond_musculoskeletal", "cond_knees"]}],
                "mentions": [mention("n1", "present", "m1", "My knee hurts"), {"item": "n1", "state": "present"},
                             {"item": "n1", "state": "sore", "evidence": [{"message_id": "m1", "quote": "hurts"}]}],
                "edges": [{"from": "n1", "to": "n1"}]}
    _, problems, _ = review(proposal, ctx(store, conv))
    text = " | ".join(map(str, problems))
    for expected in ("body_site", "cond_knees", "mentions[1]: needs evidence", "mentions[2]: needs an item and a state",
                     "edges[0]: needs from, to and a type"):
        assert expected in text, expected


def test_a_missing_drug_name_and_an_unknown_drug_are_reported_together():
    store, conv = setup([("m1", "user", "Bought some Nolotil, took one last night.")])
    proposal = {"new_items": [{"ref": "n1", "kind": "medication", "title": "Nolotil", "drug_said": "Nolotil",
                               "drug_candidates": ["notarealdrugname"], "categories": ["med_pain_nsaid"]}],
                "mentions": [mention("n1", "present", "m1", "took one last night")]}
    _, problems, _ = review(proposal, ctx(store, conv))
    text = " | ".join(map(str, problems))
    assert "not named" in text and "RxNorm" in text


def test_a_measurement_needs_a_reading_and_a_drug_is_never_caused_by_a_condition():
    store, conv = setup([("m1", "user", "My doctor doubled my blood pressure pill because my readings were high.")])
    pill = store.add_item(P, "medication", "lisinopril", "chronic")
    proposal = {"new_items": [{"ref": "n1", "kind": "measurement", "title": "Blood pressure", "categories": ["vitals"]}],
                "mentions": [mention("n1", "present", "m1", "my readings were high"),
                             mention(pill, "present", "m1", "doubled my blood pressure pill", note="dose doubled")],
                "edges": [{"from": pill, "type": "due_to", "to": "n1",
                           "evidence": [{"message_id": "m1", "quote": "because my readings were high"}]}]}
    _, problems, _ = review(proposal, ctx(store, conv, [pill]))
    text = " | ".join(map(str, problems))
    assert "records a reading" in text and "due_to starts from what was caused" in text


def test_what_still_fails_after_the_retry_is_dropped_when_written():
    store, conv = setup([("m1", "user", "My doctor doubled my blood pressure pill because my readings were high.")])
    pill = store.add_item(P, "medication", "lisinopril", "chronic")
    proposal = {"new_items": [{"ref": "n1", "kind": "measurement", "title": "Blood pressure", "categories": ["vitals"]},
                              {"ref": "n2", "kind": "finding", "title": "High blood pressure",
                               "categories": ["cond_circulatory"]}],
                "mentions": [mention("n1", "present", "m1", "my readings were high"),
                             mention("n2", "present", "m1", "my readings were high"),
                             mention(pill, "present", "m1", "doubled my blood pressure pill", note="dose doubled")],
                "edges": [{"from": "n2", "type": "due_to", "to": pill,
                           "evidence": [{"message_id": "m1", "quote": "because my readings were high"}]},
                          {"from": pill, "type": "due_to", "to": "n2",
                           "evidence": [{"message_id": "m1", "quote": "because my readings were high"}]}]}
    res = apply(proposal, ctx(store, conv, [pill]))
    kinds = sorted(it["kind"] for it in store.items(P))
    assert kinds == ["finding", "medication"]            # the measurement without a reading was not written
    assert len(res.edges_written) == 1 and any("due_to starts from a medication" in d for d in res.dropped)
