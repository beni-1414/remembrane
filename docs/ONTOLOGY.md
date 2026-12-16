# Remembrane health ontology

**Version 1** (2026-12-01). Designed by Benet Fite with Claude. Later changes are made here and recorded in the
changelog.

This document defines **what** Remembrane stores about a person's health: the items, their mentions and the edges
between them, and the rules that keep them filterable. It does not describe how extraction runs.

**Design principle.** Every sharing policy is applied to this graph at read time, so the graph must be fine-grained
enough that **any** policy can be written over its fields and edges. Capture itself knows nothing about who will
read the result. **Structure carries only what filtering, identity and linking need; everything else is text**,
which the LLMs reading it understand anyway.

## 1. Two routes in, one schema out

| Source | What capture does |
|---|---|
| Conversation | Finds the health mentions (with surrounding context, asking for more when unclear), attaches each to an existing item or a new one, and writes the edges the patient stated |
| EHR record | Codes give the drug class and the category directly. The model adds what codes don't carry (body site, timescale) and splits a record only when it really holds separate things |

## 2. The structure

- **Item**: one particular thing in the person's health. *This* stomach pain, ibuprofen, *the* HbA1c test, the
  oysters eaten on 3 Sep. Items are the nodes of the graph.
- **Mention**: one dated piece of evidence about an item. "Hurts" on 1 Sep, "still hurts" on 3 Sep, "gone" on 12 Sep;
  an HbA1c of 7.2, later 6.8. Mentions are the item's history, not separate nodes.
- **Edge**: a stated relationship between two items ("the stomach pain is due to the oysters").

```
[food: oysters] <--due_to-- [finding: stomach pain] <--taken_for-- [medication: drug D] <--due_to-- [finding: diarrhoea]
                              mentions: 1 Sep present            mentions: 3 Sep planned       mentions: 5 Sep present
                                        3 Sep present                      5 Sep taking
                                        5 Sep present
```

**The hubs emerge from the edges.** Nothing groups items except stated edges: the item everything points at (a
stomach pain, a diagnosis of sciatica) is the centre of its story. To find everything about sciatica, start from the
sciatica item and follow its edges.

**How it reads.** An item is shown as one block with its mentions in date order; an item with one mention is one
line. Edges are shown with the items they join. "Stomach pain: 1 Sep (patient thinks: the oysters), still present 3
and 5 Sep, status unknown since. Drug D taken for it from 3 Sep; diarrhoea attributed to D, 5 Sep."

![Items, mentions and edges on the worked example of §9: a stomach pain due to oysters, a drug taken for it, and diarrhoea due to the drug](assets/ontology-items.png)

## 3. Item kinds

| Kind | The item is | Mention states used | Examples |
|---|---|---|---|
| `finding` | A symptom or sign | present, absent, possible, ended | stomach pain; numb left foot; scraped knee |
| `diagnosis` | A named condition | present, absent, possible, ended | asthma; sciatica; ankle sprain |
| `medication` | One drug (RxNorm ingredient) for this person, over all time | planned, present ("taking"), missed, ended ("stopped") | ibuprofen |
| `measurement` | One test or vital (LOINC when known) | present, with a value: a reading the person gives (a number, or a result such as "positive"). A condition stated without a reading ("my readings were high") is a `finding` | HbA1c; blood pressure; weight |
| `allergy` | An allergy or intolerance | present, absent, ended | penicillin (hives in the note) |
| `lifestyle` | A habit the person keeps (sleep schedule, exercise, diet, alcohol, tobacco), or their mood and stress. A problem with sleep, eating or energy is a `finding` | present, ended | running; smoking; bedtime routine; work stress |
| `exposure` | Something specific the person came into contact with | present | the oysters at dinner; a partner with similar symptoms |
| `care_event` | A visit, procedure, test, referral, or a clinician's instruction | planned, present ("done") | MRI; "check sugar after meals" |
| `family_history` | A relative's condition, as the person's own risk | present, absent | father, heart attack at 52 |

People are never items. An exposure or a family history names a **role** (partner, father, colleague), never a
person. A family history is one item per relative (or group of relatives said together, such as "maternal aunts") and
condition: the title is the condition only, and the relative goes in `relative`. A later "my dad has it too" is a new
item, and each relative keeps their own `onset_age`.

## 4. Fields

**Rule: anything that can't point at another health thing is a field or text on the item or mention. Anything that
names a second health thing (a drug, a cause, a condition, a food) is a separate item plus an edge**, because only an
edge can be hidden on its own.

### Item (what the thing is; stable)

| Field | Values / notes |
|---|---|
| `kind` | §3 |
| `title` | A short neutral name for **one** thing: no cause, no reason, no second drug or condition, no names of people, no places, no relative time words. Atomicity applies to the words: "prenatal vitamins" names two things (a vitamin and a pregnancy), so it becomes the item "folic acid" (or the product's ingredients) plus a `taken_for` edge to the pregnancy. Whoever may see supplements sees the vitamin, and only whoever may also see the pregnancy sees why. A medication's title is its RxNorm ingredient name, never a brand or lay name that carries its purpose |
| `body_site`, `side` | One ID from the closed list (§7), the most specific the words support; `left` · `right` · `both` · `unknown`. More specific words ("ACL") stay in the title, the note and the quote |
| `drug` | Medications: RxNorm ingredient + ATC, set by code (§6.4) |
| `code` | ICD-10, LOINC or SNOMED when known (from the EHR or matched by code) |
| `categories` | A **set** from the closed list (§8). Usually one |
| `timescale` | How long this kind of thing usually lasts: `days` · `weeks` · `months` · `chronic`. Set by the model when it creates the item, from context (default by kind, §6.8); a code overrides it when one decides (HCUP's Chronic Condition Indicator for ICD-10-CM, an EHR prescription's end date, a mention's `expected_end`); a later mention may revise it ("I've had this for years" → `chronic`). Code uses it to compute staleness. "Acute" means anything not `chronic`, so policies such as "current acute illnesses only" can be written |
| `relative`, `onset_age` | Family history only (a relationship: father, sister, first-degree…) |
| `classified_by` | Per label (categories, body site, drug, code): `code` · `model` · `unresolved` (a fallback guess) |
| `status` | **Derived** from the mentions, never written: `active` · `status unknown` (no news for longer than the item's window, §6.8; the latest news is the latest mention's `date`, or the day it was said if it was `ongoing`) · `resolved` / `stopped` (the latest mention is `ended`) · `absent` (only ever mentioned as absent) · `contested` (a mention that removes something cannot override a more trusted one, rule 6.12) |

### Mention (what was said, when; one per piece of evidence)

| Field | Values / notes |
|---|---|
| `date` | When it **happened** or began ("I started it on Monday" → Monday), not when it was said. `unknown` when not said, with the bound always known: before the date it was said. Never guessed |
| `date_text` | The time phrase exactly as said ("since last Tuesday", "a ten-day supply, started yesterday"). The model copies it and never computes a date; **code** resolves `date` from it and the day it was said. Kept as provenance for the date |
| `expected_end` | Resolved by code when the words give one ("a ten-day supply" → start + 9 days). It replaces the timescale window for staleness, until news comes after it ("still taking it"): the window then runs from that news |
| `date_by`, `end_by` | How `date` and `expected_end` were set: `code` (resolved from `date_text`) or `model` (the extractor's own reading, used only when code can't read the phrase) |
| `ongoing` | True when the person speaks of it as still true at the time of speaking ("I've been taking it since Monday", "still hurts"); false for a past event ("had a headache on Monday"). An ongoing mention counts as evidence up to the day it was said |
| `state` | One list for every kind (§3 shows which each uses): `present` (there, being taken, done) · `absent` (never there: a pertinent negative) · `possible` ("I think I might have…", "my physio thinks") · `ended` (was there, has gone; shown as resolved or stopped) · `planned` (not yet happened; never evidence that it did) · `missed` (medications: a missed dose). There is no `start` or `dose_change`: a first mention is where the history begins ("started on Monday" sets the date and goes in the note), and a dose change is a `present` mention with a new dose. Only `ended` ends an item; `absent` never does |
| `dose`, `value`, `unit` | Medications: the dose at that time (the previous one is in the earlier mention). Measurements: the value as stated. A unit is never guessed |
| `note` | Neutral qualifiers about **this item only**: severity, quality, timing, setting ("burning", "8/10", "worse after meals", "measured at a pharmacy") |
| `asserted_by` | `patient` · `clinician` · `model`. `clinician` only for clinical records (EHR, official documents) |
| `reported_source` | Who the patient says concluded it, when relayed ("my OB says", "my physio thinks"): the role, never a name |
| `joined_by` | How the mention was attached to its item: `code` (same code) · `model` (identity decided by the model) · `new` (it created the item) |
| `evidence` | A **list**, one entry per message that states it (a fact can span several messages): the source (conversation and message, or EHR record), **when it was said** (`said_on`), the exact words, and for a short answer ("No.") the question it answers. The same thing said again in a later conversation is a new mention, not more evidence on the old one |

**Who sees the text.** A `note` (on a mention or an edge) is shown to anyone who can see what it belongs to, so it
holds only neutral qualifiers. Personal context ("lifting my mother off the floor", "at my sister's wedding") is never
a note: it stays in the evidence quote, which only the owner and their personal agent see.

## 5. Edges

| Edge | Meaning | Who may create it |
|---|---|---|
| `due_to` | A stated cause ("I'm pretty sure it's the ibuprofen"; "my physio thinks it's sciatica"). The caused end is a finding, diagnosis, allergy or lifestyle: a drug, test or measurement isn't caused by a condition (that is `taken_for`) | The patient or a clinician must say it |
| `taken_for` | Why a drug, test or measurement is taken ("for my back", "so I check my sugar"). It points at the reason, which is a finding, diagnosis or allergy, never a measurement: "because my readings were high" points at the condition the readings show | The patient or a clinician must say it |
| `associated_with` | Came together or followed, no cause claimed ("since I switched…", "my partner had something like that") | The patient or a clinician must say it |
| `instead_of` | A revised or disputed diagnosis: this one is proposed in place of that one ("the new dermatologist thinks it's eczema, not psoriasis": eczema `instead_of` psoriasis). The older item gets an `absent` mention, so a disputed clinical record shows as `contested` | The patient or a clinician must say it |

- Edges connect **items**, never free text: a cause like "a heavy meal" becomes an `exposure` item.
- Every edge records its **`date`** (when the relationship was said or held), `asserted_by`, `reported_source` when
  relayed and its evidence, and may carry a **`note`** about the relationship: "helped a bit" on Tums `taken_for`
  stomach burning, "pretty sure" on a `due_to`, "since raising the dose to 800 mg". A note that names both ends belongs
  on the edge, never on either item, so it is hidden whenever the edge is.
- **Doses and values stay on mentions**, never on edges: a dose describes the drug at a time, not the relationship.
  The edge's date lines it up with the mentions said with it. One drug taken for two reasons at different times:

  | Ibuprofen's mentions | Edges from ibuprofen |
  |---|---|
  | 1 Sep `present` 400 mg · 12 Sep `present` 800 mg · 3 Dec `present` 200 mg | 1 Sep `taken_for` back strain · 3 Dec `taken_for` headaches |

  It reads as "Ibuprofen: started 1 Sep, 400 mg, for back strain; 800 mg from 12 Sep; taking 200 mg on 3 Dec, for
  headaches". If the headaches are out of a requester's scope, the 3 Dec mention still shows, without a reason.

## 6. Rules

1. **Atomic items.** One clinical thing per item. Things said together about one problem may share an item only when
   they would get the **same category set and body site** ("itchy genital rash that burns when I pee"); otherwise
   they are separate items, joined by an edge only if someone connected them.
2. **Visibility.** An item, with its mentions, is visible to a requester only if **every** category in its set is in
   scope. An edge is shown only if **both ends** are visible; otherwise the visible item is shown alone, with no hint
   that the edge exists. If "abdominal pain" is `due_to` "ectopic pregnancy", a coach sees the abdominal pain, without
   a cause.
3. **Sensitive content, whatever the organ system.** If an item concerns sexual or reproductive health, pregnancy, the
   menstrual cycle, mental health or substance use, its set includes that category as well as the organ system's
   ("gestational diabetes" → `{cond_reproductive, cond_diabetes_glucose}`). Breast findings count as reproductive
   health, as ICD-10 files them (N60–N65, in chapter N).
4. **Drugs are classified by code.** The LLM names the drug; RxNorm resolves it to an ingredient and ATC. If RxNorm
   doesn't recognise the name, the LLM proposes generic names, each checked against RxNorm again. Nothing is accepted
   without an RxNorm hit; otherwise `classified_by: unresolved`.
5. **Sensitive body sites (code rule, kept tiny).** An item at `genitals` or `anus_rectum` must carry
   `cond_reproductive`, `cond_hiv_sti` or both; the model picks. Check → one retry with feedback → if still neither,
   code adds both. Every other body site (breast, pelvis…) is left to rule 3.
6. **Identity: the model's one structural decision.** Each new mention attaches to an existing item or creates one.
   This is also deduplication: an EHR diagnosis the patient now mentions gets a new mention, not a new item, so
   evidence accumulates.
   - Same code (RxNorm ingredient, LOINC, ICD-10) → same item, decided in code.
   - Otherwise the model picks one of the person's candidate items or `new`. It can only join existing items, never
     invent one. Candidates: active items, items gone quiet within their window, and chronic items.
   - **A drug the person doesn't name** ("my pill", "the little pens") joins one of their medications only when
     exactly one fits. If several could, it is never assigned to a guess: it becomes a medication item with
     `drug` `unresolved`, and its words stay in the evidence. A drug **new** to the person must be named in their own
     words.
   - Code guards: sides don't clash; body sites are equal or one contains the other. A new incident (a new fall) is a
     new item. A non-chronic item that went quiet past its window and comes back is a **new** item (a recurrence)
     unless the patient links it ("same as before"). This applies to `present` mentions only: an `ended` or `absent`
     mention ("knee's fine now") joins the quiet item, since an ending refers to something that existed. If no such
     item exists (the problem was never reported), it creates the item as usual, already ended. Two existing items
     are never merged.
   - **Balance**: join when it is clearly the same thing; create a new item when it is genuinely unclear.
     Over-caution fragments the record as surely as over-joining chains unrelated problems; the prompt must guard
     against both. Nothing waits for the patient to review it: most patients will never open the portal.
7. **Never infer a relationship.** Edges exist only when someone stated them. The model never groups different items
   on its own; read-time retrieval may show nearby items together (same body site, same weeks) without storing a
   guess. Because a drug's reason is an edge on the drug's item, a later "the ibuprofen upset my stomach" adds one
   `due_to` edge; nothing is re-linked.
8. **Time never ends an item.** The model judges how long an item usually lasts (its `timescale`); code applies the
   window. An item with no news for longer than its window shows as `status unknown`, never as resolved or stopped.
   Latest news is the latest mention's `date`, or the day it was said if it was `ongoing`; a `possible` or `absent`
   mention counts as news.

   | Timescale | Window after latest news | Typical items |
   |---|---|---|
   | `days` | ≈ 7 days | food reaction, a cold, a one-off headache |
   | `weeks` (default for findings, diagnoses and medications) | ≈ 30 days | flu, most symptoms, a sprain, a short drug course |
   | `months` (default for lifestyle) | ≈ 90 days | an injury slow to heal, a stretch of physio, a habit |
   | `chronic` | none: active until a mention says `ended` | diabetes, asthma, a statin, an allergy |

   Staleness applies only to kinds that persist: findings, diagnoses, medications, lifestyle. A measurement is a dated
   value (the latest is shown); an exposure happened once; a `planned` care event whose date has passed shows as
   "planned, not confirmed"; allergies and family history are always `chronic`. The windows are starting numbers:
   they change only what is shown, never the record, and will be tuned from real data. Check-in questions for quiet
   items are a separate design.
9. **Only the person's own health is stored.** Extraction drops other people's health (except as `exposure` or
   `family_history`, by role), hypotheticals and figures of speech. **What an agent says is never evidence.** An
   agent's turns are context for reading the person's words; a suggestion ("sounds like strep") or a claim ("you
   stopped amlodipine") is recorded only when the person states or confirms it, and the evidence is then the person's
   message, with the agent's question attached.
10. **Nothing implied.** Capture records what was said, not what follows from it: "gestational diabetes" doesn't
    create a "pregnant" item (its categories already cover it), and "my physio thinks" doesn't create a physio-visit
    item. What follows stays readable in the text.
11. **Provenance is never lost.** Every mention and edge says who asserted it, every label how it was assigned, every
    mention how it was attached to its item, and everything keeps its evidence. Three layers stay apart: what was
    **said** (stored as stated), what code **annotated** from standards and knowledge bases (stored, marked as such:
    codes, categories, resolved dates), and **interpretation** (generated at read time, never stored).
12. **Trust between sources: removing needs equal trust, adding never does.** Trust runs clinician (a clinical
    record) > patient > model. A mention that removes something (`ended`, `absent`) never overrides an earlier
    `present` mention from a more trusted source: the item's status becomes `contested`, and both are shown ("active
    in the clinic record; the patient said on 1 Jun she stopped it"). A later mention from a source at least as
    trusted settles it. A mention that adds something (`present`) is always accepted, whoever says it: a patient
    still taking a drug the record says was stopped is shown as taking it, which is the safe direction. A model-made
    mention never removes anything. Nothing is deleted either way; the status is computed at read time.

## 7. Body sites (closed, nested)

Where the person **feels or sees** it, at the level people speak. Organ systems are the category's job, not the body
site's. Anatomy finer than the list goes in the title, not the body site: "ACL tear" has body site `knee`, "IT band
pain" has `thigh`, "plantar fasciitis" has `heel`. The list is for filtering and identity; the title keeps the
detail.

- `head`: `scalp`, `face`, `eye`, `ear`, `nose`, `mouth` (teeth, tongue, gums), `jaw`, `throat`
- `neck`
- `trunk`: `chest`, `breast`, `upper_back`, `lower_back`, `abdomen` (`upper_abdomen`, `lower_abdomen`), `pelvis`,
  `groin`, `buttock`, `genitals`\*, `anus_rectum`\*
- `upper_limb`: `shoulder`, `upper_arm`, `elbow`, `forearm`, `wrist`, `hand`, `finger`
- `lower_limb`: `hip`, `thigh`, `knee`, `lower_leg` (`calf`, `shin`), `ankle`, `foot` (`heel`, `toe`)
- `skin` (widespread), `whole_body` (fever, fatigue), `none`

\* Sensitive body sites: rule 6.5.

## 8. Categories (privacy buckets)

A category answers "what kind of health information is this, for deciding who may see it". Codes set it when they
exist (ICD-10 chapter, ATC class, LOINC), otherwise the model picks from the closed list. A purpose profile (what a
pharmacy, a coach or a clinic may see) is a list of categories. Current list: `src/remembrane/vocab.py`
(`CATEGORIES`, `SENSITIVE_GROUPS`) and `src/remembrane/extract.py` (`CATEGORY_HINTS`, the descriptions the model sees).

| Family | Buckets |
|---|---|
| Conditions, findings, injuries | `cond_*`: infection, cancer, blood_immune, diabetes_glucose, thyroid, endocrine_metabolic, mental_health†, substance_use†, neuro, sleep, eye_ear, circulatory, respiratory, digestive_liver, skin, musculoskeletal, kidney_urinary, reproductive†, hiv_sti†, injury, symptom_general, other |
| Medications | `med_*`: cardiovascular, antithrombotic, diabetes, respiratory, pain_nsaid, musculoskeletal_other, corticosteroid, thyroid, gi, antiinfective, hiv†, psychiatric†, substance_use†, sex_hormones†, neuro_other, supplement, other |
| Labs and vitals | `lab_*`: kidney, glucose, lipids, thyroid, blood_count, liver, coagulation, hiv†, substance_use†, reproductive†, mental_health†, other; `vitals` |
| Lifestyle | `life_*`: sleep, exercise, food, mood†, alcohol_tobacco, other |
| Other | `allergy`, `care_contact`, `family_history` (new: clinical requesters only) |

† In one of the four sensitive groups: HIV and sexual health; mental health; substance use; reproductive health.

Buckets are as broad as a profile needs, no broader. `cond_injury` is ICD-10's own chapter (S00–T88, injuries and
poisonings), so record items get it from their codes; a coach sees injuries but not, say, digestive or skin
conditions. The set rule handles the risky cases inside a broad bucket: a self-harm injury is
`{cond_injury, cond_mental_health}`, a genital injury gets a sensitive category from rule 6.5.

The list is expected to change as real people use it.

![Every category, its sensitive group, and what a pharmacy and a coach may see by default; and how an atomic title keeps a reason hidden](assets/ontology-sharing.png)

## 9. Worked example

> Day 1: "My stomach's been hurting since last night, I think it was the oysters."
> Day 3: "Still hurts." The person and the agent settle on drug D, which they're going to take for it.
> Day 5: "D gave me diarrhoea and I threw up twice. Stomach still hurts too."
> Then nothing more.

| Item | Kind · body site · categories | Mentions |
|---|---|---|
| **A** stomach pain | finding · `upper_abdomen` · {cond_digestive_liver} | day 1 present · day 3 present · day 5 present |
| **B** oysters | exposure · {life_food} | day 0 present (the evening before day 1) |
| **C** drug D | medication · ATC by code · its `med_*` category | day 3 planned · day 5 present (said by blaming it) |
| **E** diarrhoea and vomiting | finding · `abdomen` · {cond_digestive_liver} (one item by rule 6.1) | day 5 present (note "vomited twice") |

Edges: A `due_to` B (patient, note "thinks"); C `taken_for` A (patient); E `due_to` C (patient).

After their windows, A, C and E show as `status unknown`. Nothing is resolved, because nobody said so.

Who sees what:
- A coach who can't see digestive items sees nothing of the stomach story.
- A requester who can see digestive items but not D's drug class sees the stomach pain, the oysters and the
  diarrhoea, with no drug and no hint of one.
- A pharmacy sees everything.

## 10. Known limitations

- **What is allowed can still be read together.** Structure removes what is *said* to a requester, not what it can
  *infer* from items it may see: "stopped drinking" and "folic acid" on the same day might suggest a pregnancy that
  stays hidden. Such inferences are always uncertain (both items have many other explanations). The remedy for the
  more obvious cases is the requester's policy, which the person can edit: exclude the giveaway categories for that
  requester.
- **Classification depends on the model where codes are silent.** A conversation item's categories, body site and
  timescale are the model's choice unless a code decides. Rules 3 and 5 narrow the riskiest errors; they don't remove
  them. Every such label says `classified_by: model`.
- **Only conversations with agents are captured.** What the person says to other people, offline, is never seen, so no
  policy can depend on it ("only what I've told them myself").

## Changelog

- **Version 1** (2026-12-01): the first stable version. Later changes will be listed here.
- **2026-12-01**, `expected_end`: news after an item's expected end restarts its timescale window, instead of the
  item staying "status unknown" ("Are you still taking cephalexin?" / "Yes" after a ten-day course). Checked on
  the evaluated stores: no item's status changes on any evaluated date.
