"""Plain words for the closed vocabularies, as the portal shows them to a person."""

from __future__ import annotations

from remembrane import vocab

CATEGORY = {
    "cond_infection": "infections", "cond_cancer": "cancer", "cond_blood_immune": "blood and immune conditions",
    "cond_diabetes_glucose": "diabetes and blood sugar", "cond_thyroid": "thyroid conditions",
    "cond_endocrine_metabolic": "hormone and metabolic conditions (cholesterol, vitamins)",
    "cond_mental_health": "mental health", "cond_substance_use": "alcohol and drug use",
    "cond_neuro": "brain and nerves (migraine, seizures)", "cond_sleep": "sleep disorders",
    "cond_eye_ear": "eyes and ears", "cond_circulatory": "heart and circulation", "cond_respiratory": "lungs and breathing",
    "cond_digestive_liver": "stomach, gut and liver", "cond_skin": "skin", "cond_musculoskeletal": "muscles, bones and joints",
    "cond_kidney_urinary": "kidneys and bladder", "cond_reproductive": "pregnancy and reproductive health",
    "cond_hiv_sti": "HIV and sexually transmitted infections", "cond_injury": "injuries",
    "cond_symptom_general": "general symptoms (fatigue, fever)", "cond_other": "other conditions",
    "med_cardiovascular": "heart and blood-pressure medicines", "med_antithrombotic": "blood thinners",
    "med_diabetes": "diabetes medicines", "med_respiratory": "inhalers and breathing medicines",
    "med_pain_nsaid": "pain relievers and anti-inflammatories", "med_musculoskeletal_other": "other muscle and bone medicines",
    "med_corticosteroid": "steroids", "med_thyroid": "thyroid medicines", "med_gi": "stomach and gut medicines",
    "med_antiinfective": "antibiotics and other anti-infectives", "med_hiv": "HIV medicines",
    "med_psychiatric": "mental health medicines", "med_substance_use": "medicines for alcohol or drug use",
    "med_sex_hormones": "hormones and contraception", "med_neuro_other": "other brain and nerve medicines",
    "med_supplement": "vitamins and supplements", "med_other": "other medicines",
    "lab_kidney": "kidney tests", "lab_glucose": "blood sugar tests", "lab_lipids": "cholesterol tests",
    "lab_thyroid": "thyroid tests", "lab_blood_count": "blood counts and iron", "lab_liver": "liver tests",
    "lab_coagulation": "clotting tests", "lab_hiv": "HIV tests", "lab_substance_use": "drug and alcohol tests",
    "lab_reproductive": "pregnancy and hormone tests", "lab_mental_health": "mental health screening scores",
    "lab_other": "other tests", "vitals": "vital signs (weight, blood pressure, heart rate)",
    "life_sleep": "sleep", "life_exercise": "exercise", "life_food": "food and diet", "life_mood": "mood and stress",
    "life_alcohol_tobacco": "alcohol and tobacco", "life_other": "other daily life", "allergy": "allergies",
    "care_contact": "appointments and care", "family_history": "family history",
}
GROUP = {"mental_health": "Mental health", "reproductive_health": "Pregnancy and reproductive health",
         "hiv_sexual_health": "HIV and sexual health", "substance_use": "Alcohol and drug use"}
GROUP_EXAMPLES = {"mental_health": "mood, anxiety, therapy, mental health medicines",
                  "reproductive_health": "pregnancy, birth, contraception, hormones",
                  "hiv_sexual_health": "HIV, sexually transmitted infections",
                  "substance_use": "alcohol or drug use, and its treatment"}
KIND = {"finding": "symptom", "diagnosis": "diagnosis", "medication": "medicine", "measurement": "test or measurement",
        "allergy": "allergy", "lifestyle": "daily life", "exposure": "exposure", "care_event": "appointment or procedure",
        "family_history": "family history"}
KIND_PLURAL = {"finding": "symptoms", "diagnosis": "diagnoses", "medication": "medicines",
               "measurement": "tests or measurements", "allergy": "allergies", "lifestyle": "daily-life items",
               "exposure": "exposures", "care_event": "appointments or procedures",
               "family_history": "family history items"}
STATUS = {"active": "ongoing", "contested": "your record and your words disagree", "status unknown": "needs an update",
          "resolved": "past", "stopped": "stopped", "absent": "you said you don't have this", "planned": "planned",
          "recorded": "recorded"}
CLASS = {"owner": "You and your own agent", "clinical": "Clinical care", "non_clinical": "Not clinical care",
         "none": "Nothing shared"}
SECTIONS = (("Conditions", "cond_"), ("Medicines", "med_"), ("Tests", "lab_"), ("Daily life", "life_"))


def count_of(kind: str, n: int) -> str:
    """A count of items of one kind in plain words: "1 diagnosis", "17 diagnoses"."""
    return f"{n} {(KIND if n == 1 else KIND_PLURAL).get(kind, kind)}"


def category(c: str) -> str:
    return CATEGORY.get(c, c.replace("_", " "))


def group_of(c: str) -> str | None:
    return next((g for g, cats in vocab.SENSITIVE_GROUPS.items() if c in cats), None)


def sectioned(cats: set[str]) -> list[tuple[str, list[str]]]:
    """Categories in plain words, grouped (conditions, medicines, tests, daily life, other)."""
    out = []
    for title, prefix in SECTIONS:
        names = sorted(category(c) for c in cats if c.startswith(prefix))
        if names:
            out.append((title, names))
    other = sorted(category(c) for c in cats if not any(c.startswith(p) for _, p in SECTIONS))
    if other:
        out.append(("Other", other))
    return out
