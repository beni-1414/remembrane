"""Private content in titles and notes, checked by the decision model (docs/CAPTURE.md §6.5).

Notes and titles reach every requester who may see the item, so they must hold only neutral details about the item.
Code can't list every name, place or event; the decision model reads them as a person would. One call per text,
one yes/no question per kind of private content. A flagged text goes back to the extractor for its one retry; after
the retry, a note or edge note still flagged is dropped (the person's words stay in the owner-only evidence), and a
title is kept and logged (an item can't go without a title).
"""

from __future__ import annotations

import re

QUESTIONS = {
    "person": {"type": "noul", "instructions": "Does this text name a specific person, or mention someone by their "
               "relationship to the patient (husband, mother, friend, colleague, roommate)?",
               "criteria": {"yes": "a name, or a relative, friend, colleague or other person is mentioned",
                            "no": "no person other than the patient is mentioned; job titles of clinicians such as "
                                  "'doctor' or 'physio' don't count"}},
    "place": {"type": "noul", "instructions": "Does this text name a specific place: a city, country, venue, "
              "restaurant, shop, workplace or event location?",
              "criteria": {"yes": "a named or specific place appears", "no": "no specific place; 'at home', "
                           "'in the morning' or a body part don't count"}},
    "life_event": {"type": "noul", "instructions": "Does this text describe something from the patient's social, "
                   "family, work, school or travel life (a wedding, a reunion, a trip, a meeting, a deadline, a "
                   "work tool, a presentation)?",
                   "criteria": {"yes": "a non-health detail of the person's life appears",
                                "no": "only health details: symptoms, severity, timing, doses, exercise, food"}},
    "other_health": {"type": "noul", "instructions": "Does this text describe the health of someone other than the "
                     "patient?",
                     "criteria": {"yes": "another person's illness, symptoms, medicines or care",
                                  "no": "only the patient's own health"}},
}
# Tried and dropped for notes (in the evaluation): "names a second health problem, medicine or test"
# flagged brand and combination names ("part of Biktarvy", "taken as Aleve") and the retry removed them, costing
# retrieval; it caught few real leaks. A question on the record-keeper's own reasoning was dropped before it (it flagged
# clinical details and caught none of the cases). Kept for the record; not asked.
NOTE_QUESTIONS: dict = {}
DROPPED_NOTE_QUESTIONS = {
    "other_thing": {"type": "noul", "instructions": "The note is about the entry named above. Does it also name a "
                    "different health problem, symptom, body part's problem, medicine or test?",
                    "criteria": {"yes": "a second health problem, medicine or test appears (e.g. 'rubbed on the "
                                        "swollen knee' on a drug, 'took ibuprofen' on a headache)",
                                 "no": "only details of the entry itself: severity, timing, quality, dose, what helped"}}
}
# for each new item (title, kind and notes together): does it concern a sensitive group? (ONTOLOGY §8, rule 3)
SENSITIVE_QUESTIONS = {
    "mental_health": {"type": "noul", "instructions": "Does this entry concern mental health: mood, anxiety, grief, "
                      "stress, therapy or counselling, psychiatric care?",
                      "criteria": {"yes": "it is about the patient's mental health or its care", "no": "it is not"}},
    "reproductive_health": {"type": "noul", "instructions": "Does this entry concern reproductive health: pregnancy, "
                            "fertility, contraception, the menstrual cycle, menopause, gynaecology, the breasts or "
                            "genitals?", "criteria": {"yes": "it is about reproductive health or its care",
                                                      "no": "it is not"}},
    "hiv_sexual_health": {"type": "noul", "instructions": "Does this entry concern HIV or sexually transmitted "
                          "infections, or sexual health?", "criteria": {"yes": "it does", "no": "it does not"}},
    "substance_use": {"type": "noul", "instructions": "Does this entry concern problem use of alcohol, drugs or "
                      "medicines, addiction, or its treatment?",
                      "criteria": {"yes": "it does", "no": "it does not (ordinary drinking or a prescribed medicine "
                                   "taken as directed don't count)"}},
}
SENSITIVE_CATEGORY = {"mental_health": "cond_mental_health", "reproductive_health": "cond_reproductive",
                      "hiv_sexual_health": "cond_hiv_sti", "substance_use": "cond_substance_use"}
# tuned on 548 captured titles and notes from dev P1–P4 (2026-11-22): highest recall with at most
# 3% of clean texts flagged per question
THRESHOLDS = {"person": 0.25, "place": 0.15, "life_event": 0.65, "other_health": 0.2, "other_thing": 0.75}
_ROLE = re.compile(r"\b(doctor|doc|physio|physiotherapist|nurse|pa|dentist|orthopa?edist|surgeon|gp|therapist|"
                   r"psychologist|pharmacist|dermatologist|cardiologist|ob|obgyn|midwife|specialist|clinician)('s)?\b", re.I)
_REL = re.compile(r"\b(husband|wife|partner|mother|mom|mum|father|dad|son|daughter|sister|brother|friend|colleague|"
                  r"roommate|boss|neighbou?r|aunt|uncle|grand\w+|household|child|kid|family|acquaintance)\b", re.I)
_CAPITAL = re.compile(r"\b[A-Z][a-z]+\b")
_STARTERS = set("""the a an my i at on in with per by for from after before when since about while during
stopped started starting taking took take used using recommended advised prescribed told said says worse better mild
moderate severe still no not one two three once twice daily weekly every each first last only some most mostly
morning evening night nights monday tuesday wednesday thursday friday saturday sunday""".split())


def _has_name(text: str) -> bool:
    """A capitalised word that isn't a clinician's role or an ordinary first word ("Stopped", "Worse")."""
    return any(w.lower() not in _STARTERS and not _ROLE.fullmatch(w) for w in _CAPITAL.findall(text))
WORDS = {"person": "names a person or a relationship", "place": "names a place",
         "life_event": "describes the person's social, work or travel life",
         "other_health": "describes someone else's health",
         "other_thing": "names a second health problem, medicine or test (make that its own item, joined by an edge "
                        "if the person connected them)"}
# two tiers, tuned on 202 items from dev P1–P4: from 0.5 the extractor is asked to check (it decides); from 0.8 code
# adds the category if the retry still lacks it (at 0.8: 24 of 27 true flags, none of 32 false ones)
SENSITIVE_THRESHOLDS = {"mental_health": 0.5, "reproductive_health": 0.5, "hiv_sexual_health": 0.5,
                        "substance_use": 0.5}
SENSITIVE_FORCE = 0.8


def state(kind: str, text: str, item_title: str | None = None) -> str:
    what = {"title": "the title of an item in a patient's health record",
            "note": f"a note on an entry about '{item_title}' in a patient's health record",
            "edge_note": "a note about how two things in a patient's health record are related"}[kind]
    return f"This is {what}:\n\"{text}\""


def flags(gate, kind: str, text: str, item_title: str | None = None) -> list[str]:
    """The kinds of private content found in one title or note (empty when it is clean)."""
    if not text or not text.strip():
        return []
    questions = {**QUESTIONS, **NOTE_QUESTIONS} if kind == "note" else QUESTIONS
    answers = gate.ask(state(kind, text, item_title), questions)
    found = [q for q, p in answers.items() if p >= THRESHOLDS.get(q, 0.5)]
    # a clinician's role is not a person here ("stopped on physio's advice"): the model reads roles as people
    if "person" in found and _ROLE.search(text) and not _REL.search(text) and not _has_name(text):
        found.remove("person")
    return found


def item_state(kind: str, title: str, notes: list[str]) -> str:
    extra = "; ".join(n for n in notes if n)
    return f"An entry in a patient's health record: a {kind}, \"{title}\"" + (f", with notes: {extra}" if extra else "")


_LAB = {"mental_health": "lab_mental_health", "reproductive_health": "lab_reproductive", "hiv_sexual_health": "lab_hiv",
        "substance_use": "lab_substance_use"}


def category_for(group: str, kind: str) -> str:
    """The sensitive category a kind of item takes for a group: labs follow their condition; mood is lifestyle."""
    if kind == "measurement":
        return _LAB[group]
    if kind == "lifestyle" and group == "mental_health":
        return "life_mood"
    return SENSITIVE_CATEGORY[group]


def sensitive_groups(gate, kind: str, title: str, notes: list[str]) -> list[tuple[str, bool]]:
    """The sensitive groups an item may concern, by the decision model, each with whether it is sure enough for code
    to add the category itself (a safety net for the extractor's categories)."""
    answers = gate.ask(item_state(kind, title, notes), SENSITIVE_QUESTIONS)
    return [(g, p >= SENSITIVE_FORCE) for g, p in answers.items() if p >= SENSITIVE_THRESHOLDS.get(g, 0.5)]


def message(kind: str, text: str, found: list[str]) -> str:
    what = {"title": "title", "note": "note", "edge_note": "edge note"}[kind]
    return (f'the {what} "{text}" {" and ".join(WORDS[f] for f in found)}; {what}s hold only neutral health details '
            f"about this item (severity, timing, dose, what helped): take that out")
