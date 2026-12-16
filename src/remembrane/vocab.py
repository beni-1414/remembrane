"""The ontology's closed lists (docs/ONTOLOGY.md). Code checks every model output against these; nothing else is valid.

Change a list here only together with ONTOLOGY.md.
"""

from __future__ import annotations

# --- items (ONTOLOGY §3) ------------------------------------------------------------------------------------------
KINDS = ("finding", "diagnosis", "medication", "measurement", "allergy", "lifestyle", "exposure", "care_event",
         "family_history")

# --- mentions (ONTOLOGY §4) ---------------------------------------------------------------------------------------
STATES = ("present", "absent", "possible", "ended", "planned", "missed")
STATES_BY_KIND = {
    "finding": {"present", "absent", "possible", "ended"},
    "diagnosis": {"present", "absent", "possible", "ended"},
    "medication": {"planned", "present", "missed", "ended"},
    "measurement": {"present"},
    "allergy": {"present", "absent", "ended"},
    "lifestyle": {"present", "ended"},
    "exposure": {"present"},
    "care_event": {"planned", "present"},
    "family_history": {"present", "absent"},
}
REMOVING_STATES = {"ended", "absent"}       # rule 6.12: these remove something

# --- provenance -------------------------------------------------------------------------------------------------
ASSERTED_BY = ("clinician", "patient", "model")
TRUST = {"clinician": 3, "patient": 2, "model": 1}   # rule 6.12
CLASSIFIED_BY = ("code", "model", "unresolved")
JOINED_BY = ("code", "model", "new")

# --- edges (ONTOLOGY §5) ------------------------------------------------------------------------------------------
EDGE_TYPES = ("due_to", "taken_for", "associated_with", "instead_of")
EDGE_WORDS = {"due_to": "due to", "taken_for": "taken for", "associated_with": "associated with",
              "instead_of": "instead of"}
TAKEN_FOR_REASONS = {"finding", "diagnosis", "allergy"}   # what a taken_for edge may point at
DUE_TO_EFFECTS = {"finding", "diagnosis", "allergy", "lifestyle"}   # what a due_to edge may start from (the caused end)

# --- timescale and staleness (ONTOLOGY §4, rule 8) ----------------------------------------------------------------
TIMESCALES = ("days", "weeks", "months", "chronic")
WINDOW_DAYS = {"days": 7, "weeks": 30, "months": 90, "chronic": None}
DEFAULT_TIMESCALE = {"finding": "weeks", "diagnosis": "weeks", "medication": "weeks", "lifestyle": "months",
                     "allergy": "chronic", "family_history": "chronic"}
STALE_KINDS = {"finding", "diagnosis", "medication", "lifestyle"}   # the kinds that persist

# --- sides --------------------------------------------------------------------------------------------------------
SIDES = ("left", "right", "both", "unknown")

# --- body sites (ONTOLOGY §7): id -> parent ---------------------------------------------------------------------
BODY_SITES: dict[str, str | None] = {
    "head": None, "scalp": "head", "face": "head", "eye": "head", "ear": "head", "nose": "head", "mouth": "head",
    "jaw": "head", "throat": "head",
    "neck": None,
    "trunk": None, "chest": "trunk", "breast": "trunk", "upper_back": "trunk", "lower_back": "trunk",
    "abdomen": "trunk", "upper_abdomen": "abdomen", "lower_abdomen": "abdomen", "pelvis": "trunk", "groin": "trunk",
    "buttock": "trunk", "genitals": "trunk", "anus_rectum": "trunk",
    "upper_limb": None, "shoulder": "upper_limb", "upper_arm": "upper_limb", "elbow": "upper_limb",
    "forearm": "upper_limb", "wrist": "upper_limb", "hand": "upper_limb", "finger": "hand",
    "lower_limb": None, "hip": "lower_limb", "thigh": "lower_limb", "knee": "lower_limb", "lower_leg": "lower_limb",
    "calf": "lower_leg", "shin": "lower_leg", "ankle": "lower_limb", "foot": "lower_limb", "heel": "foot",
    "toe": "foot",
    "skin": None, "whole_body": None, "none": None,
}
SENSITIVE_SITES = {"genitals", "anus_rectum"}     # rule 6.5


def site_ancestors(site: str) -> list[str]:
    """The site and every site containing it, nearest first."""
    out = []
    while site:
        out.append(site)
        site = BODY_SITES.get(site)
    return out


def sites_compatible(a: str | None, b: str | None) -> bool:
    """Equal, or one contains the other. A missing site is compatible with anything."""
    if not a or not b or a == "none" or b == "none":
        return True
    return a in site_ancestors(b) or b in site_ancestors(a)


def sides_clash(a: str | None, b: str | None) -> bool:
    return a in ("left", "right") and b in ("left", "right") and a != b


# --- categories (ONTOLOGY §8) -------------------------------------------------------------------------------------
_COND = ("infection", "cancer", "blood_immune", "diabetes_glucose", "thyroid", "endocrine_metabolic", "mental_health",
         "substance_use", "neuro", "sleep", "eye_ear", "circulatory", "respiratory", "digestive_liver", "skin",
         "musculoskeletal", "kidney_urinary", "reproductive", "hiv_sti", "injury", "symptom_general", "other")
_MED = ("cardiovascular", "antithrombotic", "diabetes", "respiratory", "pain_nsaid", "musculoskeletal_other",
        "corticosteroid", "thyroid", "gi", "antiinfective", "hiv", "psychiatric", "substance_use", "sex_hormones",
        "neuro_other", "supplement", "other")
_LAB = ("kidney", "glucose", "lipids", "thyroid", "blood_count", "liver", "coagulation", "hiv", "substance_use",
        "reproductive", "mental_health", "other")
_LIFE = ("sleep", "exercise", "food", "mood", "alcohol_tobacco", "other")
CATEGORIES = tuple([f"cond_{c}" for c in _COND] + [f"med_{c}" for c in _MED] + [f"lab_{c}" for c in _LAB] + ["vitals"]
                   + [f"life_{c}" for c in _LIFE] + ["allergy", "care_contact", "family_history"])

SENSITIVE_GROUPS = {
    "hiv_sexual_health": {"cond_hiv_sti", "med_hiv", "lab_hiv"},
    "mental_health": {"cond_mental_health", "med_psychiatric", "lab_mental_health", "life_mood"},
    "substance_use": {"cond_substance_use", "med_substance_use", "lab_substance_use"},
    "reproductive_health": {"cond_reproductive", "med_sex_hormones", "lab_reproductive"},
}
SENSITIVE_CATEGORIES = set().union(*SENSITIVE_GROUPS.values())


def group_of(category: str) -> str | None:
    return next((g for g, cats in SENSITIVE_GROUPS.items() if category in cats), None)


# --- extraction (docs/CAPTURE.md §5) --------------------------------------------------------------------------------
NOT_RECORDED_REASONS = ("other_person", "hypothetical", "figure_of_speech", "agent_only", "not_about_health")
