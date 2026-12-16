"""The text is a deliverable (CONTEXT §8): golden files over every case the spec lists. Regenerate with
UPDATE_GOLDEN=1 and read the diff before committing it."""

import os
from pathlib import Path

from remembrane import policy, render
from remembrane.store import Store

P = "maya"
TODAY = "2026-11-21"
GOLDEN = Path(__file__).parent / "golden"


def _m(s, iid, state, day, by="patient", conv=None, quote="…", said_on=None, **kw):
    m = s.add_mention(iid, state, by, "new", date=day, conversation=conv, **kw)
    s.add_evidence(m, "mention", "clinical record" if by == "clinician" else "conversation", quote,
                   message=None if by == "clinician" else f"{conv}/m1", said_on=said_on or day)
    return m


def scenario() -> Store:
    s = Store()
    s.add_person(P)
    s.record_conversation(P, "c-run", "running app", None, None, 1)

    def item(title, kind, cats, timescale="weeks"):
        iid = s.add_item(P, kind, title, timescale)
        s.set_categories(iid, set(cats), "code")
        return iid

    back = item("Back strain", "finding", ["cond_musculoskeletal"])
    _m(s, back, "present", "2026-09-01", conv="c-run", reported_source="physiotherapist",
       note="lifting a box", quote="physio says I strained my back lifting a box")
    _m(s, back, "present", "2026-11-14", conv="c-run", note="still sore on stairs", quote="still sore on stairs")
    ibu = item("ibuprofen", "medication", ["med_pain_nsaid"])
    _m(s, ibu, "present", "2026-09-01", conv="c-run", dose="400 mg", quote="taking 400 of ibuprofen")
    _m(s, ibu, "present", "2026-09-12", conv="c-run", dose="800 mg", quote="upped it to 800")
    burn = item("Stomach burning", "finding", ["cond_digestive_liver"])
    _m(s, burn, "present", "2026-11-15", conv="c-run", date_text="since the weekend", said_on="2026-11-17",
       quote="my stomach has been burning since the weekend")
    s.add_edge(P, ibu, "taken_for", back, "patient", date="2026-09-01", note="helped a bit")
    s.add_edge(P, ibu, "taken_for", back, "patient", date="2026-09-12", note="needed more")     # said again: one line
    _m(s, back, "present", None, conv="c-run", said_on="2026-11-19", note="a bit better", quote="back's a bit better")
    s.add_edge(P, burn, "due_to", ibu, "patient", date="2026-11-17", note="pretty sure")
    dep = item("Depression", "diagnosis", ["cond_mental_health"], "chronic")
    _m(s, dep, "present", "2024-03-01", by="clinician")
    ser = item("sertraline", "medication", ["med_psychiatric"], "chronic")
    _m(s, ser, "present", "2024-03-01", by="clinician", dose="50 mg daily")
    _m(s, ser, "ended", "2026-06-01", conv="c-run", quote="I stopped the sertraline in June")
    s.add_edge(P, ser, "taken_for", dep, "clinician", date="2024-03-01")
    sleep = item("Short sleep", "finding", ["cond_sleep", "life_sleep"])
    _m(s, sleep, "present", "2026-11-10", conv="c-run", note="about 5 hours a night")
    s.add_edge(P, sleep, "associated_with", ser, "patient", date="2026-11-10")
    a1c = item("HbA1c", "measurement", ["lab_glucose"])
    for i, (d, v) in enumerate([("2021-01-10", "5.9"), ("2022-01-10", "6.0"), ("2023-01-10", "6.1"),
                                ("2024-01-10", "6.0"), ("2025-01-10", "5.8"), ("2026-01-10", "5.7")]):
        _m(s, a1c, "present", d, by="clinician", value=v, unit="%")
    chest = item("Chest pain on exertion", "finding", ["cond_circulatory"])
    _m(s, chest, "absent", "2026-10-02", conv="c-run", quote="No.")
    mri = item("Knee MRI", "care_event", ["care_contact"], "days")
    _m(s, mri, "planned", "2026-11-03", conv="c-run", quote="MRI booked for the 3rd")
    fam = s.add_item(P, "family_history", "Breast cancer", "chronic", relative="mother", onset_age=52)
    s.set_categories(fam, {"cond_cancer", "family_history"}, "code")
    _m(s, fam, "present", "2026-03-01", conv="c-run", quote="my mum had breast cancer at 52")
    run = item("Running", "lifestyle", ["life_exercise"], "months")
    _m(s, run, "present", "2026-11-16", conv="c-run", note="5 km, easy", quote="did an easy 5k")
    return s


def render_scope(s: Store, pid: str) -> str:
    sc = policy.Scope(s.policy(P, pid), s, P, TODAY)
    titles = {it["id"]: it["title"] for it in sc.items()}
    apps = {"c-run": "running app"}
    blocks = [render.item_text(it, sc.status(it["id"]), sc.mentions(it["id"]), sc.edges(it["id"]), titles, apps,
                               owner=sc.owner)
              for it in sorted(sc.items(), key=lambda it: it["title"].lower())]
    return "\n\n".join(blocks) + "\n"


def _check(name: str, text: str):
    path = GOLDEN / f"{name}.txt"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    assert path.read_text(encoding="utf-8") == text, f"{name}: rendering changed (UPDATE_GOLDEN=1 to accept)"


def test_golden_owner():
    _check("owner", render_scope(scenario(), "owner"))


def test_golden_coach():
    _check("fitness", render_scope(scenario(), "fitness"))


def test_golden_pharmacy():
    _check("refill", render_scope(scenario(), "refill"))


def test_no_ids_or_codes_and_nothing_out_of_scope_in_the_text():
    s = scenario()
    text = render_scope(s, "fitness")
    assert "it_" not in text and "mn_" not in text and "cond_" not in text
    for hidden in ("Depression", "sertraline"):
        assert hidden not in text
    assert "Stomach burning" in text            # a passing symptom: started within 21 days, not sensitive (POLICIES §1)
