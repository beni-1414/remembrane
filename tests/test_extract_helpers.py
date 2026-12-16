"""Extraction helpers that need no model: candidates, rendering, answering requests."""

from remembrane import extract
from remembrane.capture import Conversation, Turn
from remembrane.store import Store

P = "sam"


def _item(store, title, kind, timescale, day, state="present"):
    iid = store.add_item(P, kind, title, timescale)
    m = store.add_mention(iid, state, "patient", "new", date=day)
    store.add_evidence(m, "mention", "conversation", "…", said_on=day)
    return iid


def test_candidates_hold_active_quiet_and_chronic_items_not_ended_ones():
    s = Store()
    s.add_person(P)
    active = _item(s, "Knee pain", "finding", "weeks", "2026-11-10")
    quiet = _item(s, "Headache", "finding", "days", "2026-06-01")
    old = _item(s, "Back pain", "finding", "weeks", "2024-01-01")
    chronic = _item(s, "Asthma", "diagnosis", "chronic", "2019-01-01")
    ended = _item(s, "Cold", "finding", "days", "2026-11-01", state="ended")
    ids = {it["id"] for it, _ in extract.candidate_items(s, P, "2026-11-21")}
    assert ids == {active, quiet, chronic} and old not in ids and ended not in ids


def test_requests_reveal_items_and_turns():
    s = Store()
    s.add_person(P)
    knee = _item(s, "Right knee pain", "finding", "weeks", "2025-01-01")
    conv = Conversation(P, "c", [Turn("m1", "user", "a", "2026-11-21"), Turn("m2", "assistant", "b", "2026-11-21"),
                                 Turn("m3", "user", "c", "2026-11-21")])
    text, revealed = extract._answer_requests([{"turns": ["m1", "m2"]}, {"search": "knee"}], conv, s, P, "2026-11-21")
    assert "[m1] USER" in text and "[m2] AGENT" in text and knee in revealed


def test_the_prompt_is_built_from_the_vocabulary():
    p = extract.system_prompt()
    assert "cond_hiv_sti" in p and "anus_rectum" in p and "family_history" in p and "{" in p


def test_recorded_measurements_are_candidates_and_show_their_latest_value():
    s = Store()
    s.add_person(P)
    a1c = s.add_item(P, "measurement", "HbA1c", "weeks")
    for day, v in (("2025-08-01", "7.9"), ("2026-02-01", "7.4")):
        m = s.add_mention(a1c, "present", "clinician", "new", date=day, value=v, unit="%")
        s.add_evidence(m, "mention", "ehr", "…", said_on=day)
    old = s.add_item(P, "measurement", "Weight", "weeks")
    s.add_evidence(s.add_mention(old, "present", "patient", "new", date="2024-01-01", value="80", unit="kg"),
                   "mention", "conversation", "…", said_on="2024-01-01")
    cands = dict((it["id"], st) for it, st in extract.candidate_items(s, P, "2026-11-05"))
    assert a1c in cands and old not in cands
    line = extract.render_item(s.item(a1c), cands[a1c])
    assert "latest: 7.4 % on 2026-02-01" in line
