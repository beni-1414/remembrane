"""Categories from codes (docs/ONTOLOGY.md §8, docs/CAPTURE.md §6.4). Codes set an item's categories when they exist;
the model's proposal stands only where no code decides, and its sensitive categories are always kept.

Every function returns a **set**: one code can name two conditions (ICD-10-CM combination codes), and an item is
visible only when every category in its set is in scope.
"""

from __future__ import annotations

import re

from remembrane import vocab

# --- conditions and symptoms: ICD-10-CM -----------------------------------------------------------------------------
# (first code, last code, category), checked in order. Codes compare as strings without the dot ("F41.1" -> "F411");
# a range includes every code that starts with its last code, so "F99" covers F99 and all its subcodes.
_ICD10 = [
    ("B20", "B24", "cond_hiv_sti"), ("Z21", "Z21", "cond_hiv_sti"), ("A50", "A64", "cond_hiv_sti"),
    ("B9735", "B9735", "cond_hiv_sti"),
    ("F10", "F19", "cond_substance_use"),
    ("F01", "F99", "cond_mental_health"),
    ("A00", "B99", "cond_infection"),
    ("C00", "D49", "cond_cancer"),
    ("D50", "D89", "cond_blood_immune"),
    ("E08", "E13", "cond_diabetes_glucose"), ("R73", "R73", "cond_diabetes_glucose"),
    ("E00", "E07", "cond_thyroid"),
    ("E15", "E89", "cond_endocrine_metabolic"),
    ("G47", "G47", "cond_sleep"), ("R400", "R400", "cond_sleep"),
    ("G00", "G99", "cond_neuro"),
    ("H00", "H95", "cond_eye_ear"),
    ("I00", "I99", "cond_circulatory"),
    ("J00", "J99", "cond_respiratory"),
    ("K00", "K95", "cond_digestive_liver"),
    ("L00", "L99", "cond_skin"),
    ("M00", "M99", "cond_musculoskeletal"),
    ("N95", "N95", "cond_reproductive"),
    ("N00", "N39", "cond_kidney_urinary"),
    ("N40", "N99", "cond_reproductive"), ("O00", "O9A", "cond_reproductive"), ("Z30", "Z39", "cond_reproductive"),
    ("S00", "T34", "cond_injury"),
    ("R00", "R99", "cond_symptom_general"),
]


def _icd_norm(code: str) -> str | None:
    c = re.sub(r"[^0-9A-Za-z]", "", (code or "").upper())
    return c if re.match(r"^[A-Z]\d[0-9A-Z]", c) else None


def icd10_category(code: str | None) -> str | None:
    c = _icd_norm(code or "")
    if not c:
        return None
    for lo, hi, cat in _ICD10:
        if lo <= c and (c <= hi or c.startswith(hi)):
            return cat
    return "cond_other"


# --- combined diagnoses ---------------------------------------------------------------------------------------------
# ICD-10-CM combination codes name a second condition inside one code. The code's chapter gives the item's category (the
# first condition); these give the other condition's category, so a requester who may see the first is not shown the
# second (POLICY.md §1, "Combined diagnoses"). Prefixes compare without the dot.
_ICD_ALSO = [
    # diabetes with complications: E08-E13 + .2 kidney, .3 eye, .4 nerves, .5 circulation, .61 joints, .62 skin
    *[(f"E{d}{x}", cat) for d in ("08", "09", "10", "11", "13")
      for x, cat in (("2", "cond_kidney_urinary"), ("3", "cond_eye_ear"), ("4", "cond_neuro"),
                     ("5", "cond_circulatory"), ("61", "cond_musculoskeletal"), ("62", "cond_skin"))],
    ("I12", "cond_kidney_urinary"), ("I13", "cond_kidney_urinary"), ("D631", "cond_kidney_urinary"),
    # alcohol- and drug-induced disease outside chapter F: the cause is substance use
    ("K70", "cond_substance_use"), ("K292", "cond_substance_use"), ("K852", "cond_substance_use"),
    ("K853", "cond_substance_use"), ("K860", "cond_substance_use"), ("G621", "cond_substance_use"),
    ("G312", "cond_substance_use"), ("I426", "cond_substance_use"), ("E244", "cond_substance_use"),
    ("O9931", "cond_substance_use"), ("O9932", "cond_substance_use"), ("P043", "cond_substance_use"),
    # conditions complicating pregnancy (chapter O is reproductive)
    ("O24", "cond_diabetes_glucose"), ("O987", "cond_hiv_sti"), ("O9934", "cond_mental_health"),
    ("O10", "cond_circulatory"), ("O11", "cond_circulatory"), ("O13", "cond_circulatory"),
]
# where a diagnosis's text names a further condition: "X with Y", "X due to Y", "(Y)", "X; Y"
_PART_SPLIT = re.compile(r"\s+(?=(?:with|due to|secondary to|associated with|complicated by|complicating|"
                         r"following|caused by)\s)|\s*(?=\()|\s*;\s*", re.I)


def icd10_also(code: str | None) -> set[str]:
    """Categories of the further conditions an ICD-10-CM combination code names (none for a plain code)."""
    c = _icd_norm(code or "")
    return {cat for prefix, cat in _ICD_ALSO if c and c.startswith(prefix)} if c else set()


def split_parts(display: str | None) -> list[str]:
    """The parts of a diagnosis text that may name different conditions: the head, then each "with ...", "due to
    ...", parenthesis or "; ..." segment. One part when there is nothing to split."""
    parts = [p.strip(" ;,") for p in _PART_SPLIT.split(display or "") if p and p.strip(" ;,()")]
    return parts or ([display] if display else [])


# --- medications: ATC -----------------------------------------------------------------------------------------------
# (prefix, category), longest prefixes first.
_ATC = [
    ("J05AE", "med_hiv"), ("J05AF", "med_hiv"), ("J05AG", "med_hiv"), ("J05AJ", "med_hiv"), ("J05AR", "med_hiv"),
    ("N07B", "med_substance_use"), ("G04BE", "med_sex_hormones"), ("N06A", "med_psychiatric"),
    ("N06B", "med_psychiatric"), ("N02A", "med_pain_nsaid"), ("N02B", "med_pain_nsaid"), ("N02C", "med_neuro_other"),
    ("B01", "med_antithrombotic"), ("A10", "med_diabetes"), ("R03", "med_respiratory"), ("M01", "med_pain_nsaid"),
    ("M03", "med_musculoskeletal_other"), ("M04", "med_musculoskeletal_other"), ("M05", "med_musculoskeletal_other"),
    ("M09", "med_musculoskeletal_other"), ("H02", "med_corticosteroid"), ("H03", "med_thyroid"),
    ("A02", "med_gi"), ("A03", "med_gi"), ("A04", "med_gi"), ("A05", "med_gi"), ("A06", "med_gi"), ("A07", "med_gi"),
    ("A08", "med_gi"), ("A09", "med_gi"), ("J01", "med_antiinfective"), ("J02", "med_antiinfective"),
    ("J04", "med_antiinfective"), ("J05", "med_antiinfective"), ("N05", "med_psychiatric"), ("N03", "med_neuro_other"),
    ("N04", "med_neuro_other"), ("N07", "med_neuro_other"), ("G03", "med_sex_hormones"), ("A11", "med_supplement"),
    ("A12", "med_supplement"), ("B03A", "med_supplement"), ("B03B", "med_supplement"), ("M02AA", "med_pain_nsaid"),
    ("C", "med_cardiovascular"),
]


def atc_category(atc_ids: list[str]) -> str | None:
    """The category of the most specific matching ATC class among the item's classes."""
    best = None
    for a in atc_ids or []:
        for prefix, cat in _ATC:
            if a.upper().startswith(prefix) and (best is None or len(prefix) > best[0]):
                best = (len(prefix), cat)
    return best[1] if best else None


# --- labs and vitals: LOINC -----------------------------------------------------------------------------------------
_LOINC = {
    **{c: "lab_kidney" for c in ("33914-3", "48642-3", "48643-1", "62238-1", "98979-8", "2160-0", "2823-3", "9318-7",
                                  "14959-1", "3094-0", "2951-2", "2075-0", "17861-6")},   # + sodium, chloride, calcium
    **{c: "lab_glucose" for c in ("4548-4", "17856-6", "2345-7", "2339-0", "1558-6")},
    **{c: "lab_lipids" for c in ("2093-3", "2085-9", "13457-7", "18262-6", "2571-8")},
    **{c: "lab_thyroid" for c in ("3016-3", "3024-7", "3026-2", "8099-4")},       # + thyroperoxidase antibodies
    **{c: "lab_blood_count" for c in ("718-7", "777-3", "6690-2", "789-8", "2276-4", "2498-4", "4544-3",
                                       "2132-9", "2284-8")},
    **{c: "lab_liver" for c in ("1742-6", "1920-8", "1975-2", "6768-6", "5196-1", "16935-9")},   # + hepatitis B sAg/sAb
    **{c: "lab_coagulation" for c in ("6301-6", "34714-6", "5902-2")},
    **{c: "lab_hiv" for c in ("20447-9", "25836-8", "24467-3", "8128-1",
                               "43304-5", "20507-0")},          # HIV; chlamydia NAA, syphilis RPR
    # A lab that reveals a sensitive condition belongs to that condition's group
    **{c: "lab_substance_use" for c in ("5643-2", "75626-2")},   # ethanol in serum, AUDIT-C score
    **{c: "lab_reproductive" for c in ("2106-3", "2118-8", "15067-2", "10501-5", "2243-4", "2986-8", "2839-9")},
    # hCG (pregnancy test), urine and serum; FSH, LH, estradiol, testosterone, progesterone
    **{c: "lab_mental_health" for c in ("14334-7", "44261-6", "70274-6")},   # lithium level; PHQ-9, GAD-7 scores
    **{c: "vitals" for c in ("85354-9", "8480-6", "8462-4", "8867-4", "29463-7", "39156-5", "59408-5", "2708-6",
                             "8302-2", "8310-5", "9279-1", "55284-4")},
}

# Tests that reveal a sensitive condition, by name: a lab without one of the codes above, or one the patient
# reported, still follows the condition's group whatever the categoriser said. Test names, not health terms to hide.
_SENSITIVE_LAB_NAMES = [
    (r"\b(drug screen|tox(icology)? screen|urine drug|ethanol|blood alcohol|phosphatidylethanol|peth|"
     r"carbohydrate[- ]deficient transferrin|cdt|audit-?c|alcohol use disorders identification|cocaine|opiates? screen|amphetamines? screen|cannabinoids?|thc)\b",
     "lab_substance_use"),
    (r"\b(hcg|choriogonadotropin|pregnancy test|beta[- ]?hcg|follitropin|fsh|lutropin|luteinizing hormone|"
     r"estradiol|progesterone|testosterone|sperm|semen)\b", "lab_reproductive"),
    (r"\b(lithium|clozapine)\b.*\b(level|serum|plasma|blood|\[)", "lab_mental_health"),
    (r"\b(phq-?9|phq-?2|patient health questionnaire|gad-?7|generalized anxiety disorder 7|edinburgh postnatal|epds)\b",
     "lab_mental_health"),
    (r"\b(chlamydia|gonorrh|neisseria gonorrhoeae|syphilis|treponema|rpr|herpes simplex|hpv)\b", "lab_hiv"),
]


def sensitive_lab(text: str) -> str | None:
    t = (text or "").lower()
    return next((cat for pat, cat in _SENSITIVE_LAB_NAMES if re.search(pat, t)), None)


def from_codes(codes: list[tuple[str, str]], text: str = "") -> set[str]:
    """Categories that the item's codes (`(system, code)` pairs) and its text decide. Empty when nothing decides."""
    cats: set[str] = set()
    atc = [c for s, c in codes if s == "atc"]
    if atc and (a := atc_category(atc)):
        cats.add(a)
    for s, c in codes:
        if s in ("icd10cm", "icd-10-cm"):
            if cat := icd10_category(c):
                cats.add(cat)
            cats |= icd10_also(c)
        elif s == "loinc" and c in _LOINC:
            cats.add(_LOINC[c])
    if sens := sensitive_lab(text):
        cats.add(sens)
    return cats


def merge(code_cats: set[str], model_cats: set[str] | list[str] | None) -> tuple[set[str], str]:
    """The final category set and how it was decided (CAPTURE §6.4): the code's categories, never removed, plus every
    sensitive category the model proposed; the model's set alone when no code decides. Invalid names are dropped."""
    proposed = {c for c in (model_cats or []) if c in vocab.CATEGORIES}
    if code_cats:
        return set(code_cats) | (proposed & vocab.SENSITIVE_CATEGORIES), "code"
    return proposed, "model" if proposed else "unresolved"
