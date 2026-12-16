# The ontology at work: ten questions and nine requesters

A companion to `docs/ONTOLOGY.md`. It shows the ontology on one fictional patient: ten questions it answers from
structure alone (and one it deliberately doesn't), then how each kind of requester is defined and what each one sees.
It is meant for a skeptical reader. It is not a complete test.

## The patient: Maya, 38 (today is 21 Nov 2026)

**Items** (`[EHR]` = from a clinical record, `asserted_by: clinician`; everything else she said in conversations
with agents):

| # | Item | Kind · body site | Categories | Timescale | Mentions | Status |
|---|---|---|---|---|---|---|
| I1 | Lower back strain | diagnosis · `lower_back` | cond_injury | months | 2 Oct present (`reported_source`: physio) · 7 Nov present, note "better but still sore" | active |
| I2 | Ibuprofen | medication | med_pain_nsaid | weeks | 2 Oct present 400 mg · 15 Nov present 800 mg | active |
| I3 | Stomach burning | finding · `upper_abdomen` | cond_digestive_liver | weeks | 15 Nov present, ongoing | active |
| I4 | Recurrent major depressive disorder | diagnosis (ICD-10 F33.1) | cond_mental_health | chronic | Mar 2024 present `[EHR]` | active |
| I5 | Sertraline | medication | med_psychiatric | chronic | Mar 2024 present 50 mg `[EHR]` · 30 Oct present 100 mg | active |
| I6 | Sleep | lifestyle | life_sleep | months | 1 Nov present, note "about 5 hours a night" | active |
| I7 | Asthma | diagnosis (ICD-10 J45.20) | cond_respiratory | chronic | 2019 present `[EHR]` | active |
| I8 | Albuterol | medication | med_respiratory | chronic | 2019 present `[EHR]` · 9 Nov present, note "before runs" | active |
| I9 | Influenza | diagnosis | cond_infection | weeks | 12 Nov present | active |
| I10 | Blood pressure | measurement (LOINC 85354-9) | vitals | — | Jun 2026 124/80 mmHg `[EHR]` · 2 Nov 118/76 mmHg, note "at a pharmacy" | — |
| I11 | Penicillin | allergy | allergy | chronic | 2015 present `[EHR]`, note "hives" | active |
| I12 | Breast cancer (mother, at 45) | family_history | family_history, cond_cancer | chronic | 2 Nov present | active |
| I13 | Pregnancy | diagnosis | cond_reproductive | months | 18 Nov present (`reported_source`: OB) | active |
| I14 | Folic acid | medication | med_supplement | months | 18 Nov present 0.4 mg | active |
| I15 | Running | lifestyle | life_exercise | months | 9 Nov present, note "4 times a week" | active |
| I16 | Alcohol | lifestyle | life_alcohol_tobacco | months | 1 Nov present, note "about 10 drinks a week" · 18 Nov ended | stopped |
| I17 | Chest pain on exertion | finding · `chest` | cond_circulatory | weeks | 2 Nov absent (her "No." to an intake bot's question) | absent |
| I18 | Left knee pain | finding · `knee`, left | cond_musculoskeletal | weeks | 20 Sep present | status unknown |

**Edges:**

| # | Edge | Date | Asserted by | Note |
|---|---|---|---|---|
| E1 | I2 ibuprofen `taken_for` I1 back strain | 2 Oct | patient | |
| E2 | I3 stomach burning `due_to` I2 ibuprofen | 15 Nov | patient | "pretty sure; since raising to 800 mg" |
| E3 | I5 sertraline `taken_for` I4 depression | Mar 2024 | clinician | |
| E4 | I6 sleep `associated_with` I5 sertraline | 1 Nov | patient | "worse since the dose went up" |
| E5 | I8 albuterol `taken_for` I7 asthma | 2019 | clinician | |
| E6 | I14 folic acid `taken_for` I13 pregnancy | 18 Nov | patient | |
| E7 | I16 alcohol `associated_with` I13 pregnancy | 18 Nov | patient | "stopped when she found out" |

## Part 1: ten questions

Each answer uses only fields, mentions and edges. No text is read.

**1. What is she taking now, and why?**
Medication items whose status is `active`, plus their `taken_for` edges.
→ Ibuprofen 800 mg (for the back strain) · sertraline 100 mg (for depression; clinician) · albuterol (for asthma;
clinician) · folic acid 0.4 mg (for the pregnancy).

**2. Which acute problems has she had in the last 14 days?**
Findings and diagnoses with `timescale` ≠ `chronic` and latest news within 14 days.
→ Back strain (7 Nov), influenza (12 Nov), stomach burning (15 Nov, ongoing), pregnancy (18 Nov).
A requester's policy decides which of these it may see (Part 2).

**3. What does she attribute to her medications?**
`due_to` and `associated_with` edges whose other end is a medication.
→ Stomach burning `due_to` ibuprofen (her claim, "pretty sure"). Short sleep `associated_with` sertraline (she noted
it, without claiming a cause). The two edge types keep "she blames it" apart from "she noticed it alongside".

**4. What has a clinician confirmed, and what is only her report?**
`asserted_by` on the mentions.
→ Confirmed by records: depression, sertraline 50 mg, asthma, albuterol, penicillin allergy, BP 124/80.
Her report: everything else. The pregnancy is her report, with `reported_source: OB`. The 100 mg sertraline is her
report on top of a clinician's 50 mg.

**5. What has gone quiet and is worth asking about?**
Items whose status is `status unknown`.
→ Left knee pain: last news 20 Sep, timescale `weeks`, so stale after about 30 days. It isn't shown as resolved,
because nobody said so.

**6. How has her blood pressure moved?**
The mentions of one measurement item, in date order.
→ 124/80 (Jun, clinic record) → 118/76 (2 Nov, her report, at a pharmacy).

**7. What should a running coach know before planning her training?**
The coach's policy (Part 2) applied to the whole graph.
→ Back strain, ibuprofen (for the back), asthma and albuterol (for asthma), short sleep, running 4×/week, BP,
penicillin allergy, no chest pain on exertion, and the quiet knee pain. No depression, pregnancy, stomach or alcohol.

**8. What does she say she does not have?**
Items whose only mentions are `absent`.
→ Chest pain on exertion (2 Nov). A pertinent negative is information too, and it never ends anything.

**9. What runs in her family?**
`family_history` items.
→ Breast cancer in her mother, at 45.

**10. Has the back strain resolved?**
The item's status is derived from its mentions: the latest is `present` (7 Nov) and the timescale is `months`.
→ No: active, last news 14 days ago. It will only show as resolved when someone says so. Time alone would only make
it "status unknown".

**What it deliberately doesn't answer: "Is her back getting better, and how bad is it?"**
Severity and how something feels are free text in the notes ("better but still sore"). Structure gives the mentions
in order; judging a trend from their notes is a job for the LLM that reads them. The structure exists for
**filtering, identity and privacy**, not for analysis. Analysis is left to the models, which keeps the structure
small.

## Part 2: requesters and their policies

### How a policy is written

A policy is a list of categories plus a few filters, all over fields the ontology already has:

```yaml
requester: hr_absence          # who qualifies is decided by identity (below), not by this file
class: non_clinical            # sensitive groups only if the person allows them
categories: [cond_*]           # minus the sensitive groups, for a non-clinical class
filters:
  timescale: not_chronic       # "acute only"
  status: active
  latest_news_within_days: 30
```

**Edges follow automatically:** an edge is shown only when both of its items are visible.

- **Policies are defaults.** The person can change any of them.
- **The person creates their own.** "Friend" and "close friend" below don't ship with the app; Maya made them.
- **One requester, treated differently: copy the policy.** To give one therapist more than therapists get by
  default, Maya copies the policy, edits it, and binds that agent's identity to the copy. With one
  therapist, she simply edits the one policy.
- **Class and scope are separate.** "Clinical" means the sensitive categories *inside the requester's scope* need no
  extra permission. The scope itself (the category list) is a default the person can widen or narrow. Defaults lean
  narrow because that fails safely: a therapist who lacks something asks, and she answers in the session.
- **Identity is out of scope.** Which agent counts as which requester comes from identity: an approved list, the
  NANDA Index, or whatever identity systems agents have in future.

### The nine requesters

| Requester | Class | Categories | Filters | Maya's changes to the policy |
|---|---|---|---|---|
| **Owner** (her personal agent) | owner | everything, including her own words | — | — |
| **Clinic intake** | clinical | all `cond_*`, `med_*`, `lab_*`, `life_*`, vitals, allergy, care_contact, family_history | — | — |
| **Pharmacy** | clinical | all `med_*`, allergy, kidney / liver / coagulation / glucose / thyroid labs | — | — |
| **Therapist** | clinical (within its scope) | cond_mental_health, cond_substance_use, cond_sleep, med_psychiatric, med_substance_use, life_mood, life_sleep, life_alcohol_tobacco | — | — |
| **Running coach** | non-clinical | cond_musculoskeletal, cond_injury, cond_circulatory, cond_respiratory, cond_diabetes_glucose, cond_neuro, cond_blood_immune, cardiovascular / antithrombotic / diabetes / respiratory / pain / corticosteroid drugs, allergy, vitals, glucose and blood-count labs, life_sleep, life_exercise, life_food | — | — |
| **HR (absence)** (custom) | non-clinical | all `cond_*` | not chronic, active, news within 30 days | — |
| **Friend** (custom) | non-clinical | cond_infection, cond_injury, cond_musculoskeletal, cond_respiratory, cond_symptom_general, life_exercise | not chronic, active | — |
| **Close friend** (custom) | non-clinical | all `cond_*`, `med_*`, `life_*`, allergy | — | allows mental health; not reproductive health (yet) |
| **Insurer, prior authorization** (custom, one request) | non-clinical | made for the request: for a knee MRI, cond_musculoskeletal, cond_injury, care_contact, med_pain_nsaid | bound until the decision | — |

### What each one sees

✓ visible · · hidden. For a non-clinical requester, the sensitive groups are hidden unless Maya allowed them.

| Item | Intake | Pharmacy | Therapist | Coach | HR | Friend | Close friend |
|---|---|---|---|---|---|---|---|
| I1 back strain | ✓ | · | · | ✓ | ✓ | ✓ | ✓ |
| I2 ibuprofen | ✓ | ✓ | · | ✓ | · | · | ✓ |
| I3 stomach burning | ✓ | · | · | · | ✓ | · | ✓ |
| I4 depression | ✓ | · | ✓ | · | · | · | ✓ |
| I5 sertraline | ✓ | ✓ | ✓ | · | · | · | ✓ |
| I6 sleep | ✓ | · | ✓ | ✓ | · | · | ✓ |
| I7 asthma | ✓ | · | · | ✓ | · | · | ✓ |
| I8 albuterol | ✓ | ✓ | · | ✓ | · | · | ✓ |
| I9 influenza | ✓ | · | · | · | ✓ | ✓ | ✓ |
| I10 blood pressure | ✓ | · | · | ✓ | · | · | · |
| I11 penicillin allergy | ✓ | ✓ | · | ✓ | · | · | ✓ |
| I12 family: breast cancer | ✓ | · | · | · | · | · | · |
| I13 pregnancy | ✓ | · | · | · | · | · | · |
| I14 folic acid | ✓ | ✓ | · | · | · | · | ✓ |
| I15 running | ✓ | · | · | ✓ | · | ✓ | ✓ |
| I16 alcohol (stopped) | ✓ | · | ✓ | · | · | · | ✓ |
| I17 no chest pain on exertion | ✓ | · | · | ✓ | · | · | ✓ |
| I18 knee pain (status unknown) | ✓ | · | · | ✓ | · | · | ✓ |
| **Edges shown** | all 7 | none | E3, E4 | E1, E5 | none | none | E1–E5 |

The owner sees everything, with her own words. An insurer sees nothing until a policy is made for its request: the insurer asks Maya's agent, the agent makes a narrow policy for that prior authorization and binds the insurer to it until the decision. The agent could simply send the information, but then nothing would record what was shared or limit it; through a policy, every disclosure is versioned and audited. That small friction is the point.

### What to notice

- **HR sees "stomach burning, 15 Nov" and nothing about why.** E2 points at ibuprofen, which HR can't see, so the
  edge disappears without a trace. The flu is there; the chronic asthma and the pregnancy are not.
- **The coach sees short sleep, but not the sertraline it's linked to.** E4 is hidden; the sleep item stands alone.
- **The pharmacy sees sertraline but not depression.** A clinical requester gets everything *in its scope*, and
  conditions aren't in the pharmacy's scope. If a pharmacy should see the reasons for drugs, its profile must include
  the condition categories. The ontology supports both choices; the policy decides.
- **The close friend sees folic acid, but not the pregnancy it's for.** E6 is hidden. This works only because the
  item is titled "Folic acid", not "prenatal vitamins" (see the findings below).
- **The family history needs its own bucket.** The close friend may see `cond_cancer`, but I12 also carries
  `family_history`, and every category must be in scope. So it stays hidden.
- **Filters use fields the ontology already has:** `timescale` for "acute only", the derived status for "active",
  and the mention dates for "within 30 days". No policy needed body sites, kinds or the evidence, and none needed a
  field the ontology lacks.
