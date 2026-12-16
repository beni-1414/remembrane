# Ontology hard corpus: 20 cases

**Purpose.** Test whether `docs/ONTOLOGY.md` can be applied consistently, and correctly, to hard statements. Each case
targets one or two tricky phenomena. I wrote my expected answers first (EXPECTATIONS.md); LLM annotators, given
only ONTOLOGY.md, write theirs. Disagreements are then sorted into three bins: the doc is unclear, the ontology itself is
wrong or fuzzy, or the annotator made a mistake. The corpus later becomes the regression test for the new extractor.

**For each case, write** the items touched (existing or new), the mentions added, and the edges, with the fields that
matter:
- items: kind, title, body site and side, categories, timescale;
- mentions: state, `date_text`, ongoing, note, asserted_by, reported_source;
- identity: which existing item, or new;
- edges: type, both ends, note.

Also write what is deliberately **not** recorded.

Patient in every case: **Sam, 34**. Each case's state lists only the relevant existing items.

---

### C01 · Resolved vs absent, in one breath
**Targets:** `ended` vs `absent`.
**State:** finding **I1** fever (`whole_body`, weeks), last mention 2026-03-02 present.
**Conversation 2026-03-05, general assistant:**
> USER: Fever's gone since yesterday, and I never had a cough, so I think it was just a virus.

### C02 · A second opinion that contradicts the record
**Targets:** relayed clinician, `possible`, an EHR item the patient now disputes.
**State:** diagnosis **I1** psoriasis (ICD-10 L40.0, `skin`, chronic), `[EHR]` 2024-06.
**Conversation 2026-04-10, general assistant:**
> USER: The new dermatologist thinks it's probably eczema, not psoriasis like the old one said.

### C03 · A fact spread across turns
**Targets:** multi-message evidence, short answers, the agent's turns as context only.
**State:** nothing relevant.
**Conversation 2026-05-14 (Thursday), general assistant:**
> USER: I've been getting dizzy.
> AGENT: When did it start?
> USER: Tuesday.
> AGENT: Is it all the time?
> USER: Only when I stand up quickly.

### C04 · "Nope" to a medication question
**Targets:** a short answer ending an existing item, a relative date.
**State:** medication **I1** metformin 500 mg twice daily, `[EHR]` 2025-01, chronic.
**Conversation 2026-06-01, pharmacy refill bot:**
> AGENT: Are you still taking the metformin?
> USER: Nope, stopped about a month ago, my doctor said my numbers were good.

### C05 · A drug RxNorm may not know
**Targets:** rule 4 (unknown drug names), an as-needed single dose.
**State:** nothing relevant.
**Conversation 2026-06-20, travel assistant:**
> USER: Bought some Nolotil at a pharmacy in Spain for this toothache, took one last night and it helped.

### C06 · A supply with an end
**Targets:** `date_text`, `expected_end`, `taken_for`.
**State:** nothing relevant.
**Conversation 2026-07-08, general assistant:**
> USER: Urgent care gave me amoxicillin for 10 days for the ear infection, I started it yesterday.

### C07 · The same headache, or a new one?
**Targets:** identity after the window has passed, the patient's own linking.
**State:** finding **I1** headache (`head`, days), last mention 2026-04-12 present.
**Conversation 2026-07-15, general assistant:**
> USER: Headache again today, same kind as the ones I had in spring, behind my eyes.

### C08 · Different words, same item
**Targets:** identity across wording, a figure of speech that is also a real symptom.
**State:** diagnosis **I1** plantar fasciitis (`heel`, right, months), last mention 2026-07-01 present.
**Conversation 2026-07-20, running coach app:**
> USER: My right heel is killing me again this morning, first steps out of bed are the worst.

### C09 · One item or two, and an agent's guess
**Targets:** the merge rule, never recording the agent's suggestion.
**State:** nothing relevant.
**Conversation 2026-08-02, general assistant:**
> USER: My throat's really sore and scratchy, it hurts to swallow.
> AGENT: That could be strep, it might be worth getting tested.
> USER: Ugh. My nose is running too.

### C10 · A breast lump, hedged
**Targets:** a body site outside the sensitive list (left to the model), hedging, the category choice.
**State:** nothing relevant.
**Conversation 2026-08-11, general assistant:**
> USER: Found a small lump in my left breast in the shower, probably nothing but it's been bugging me.

### C11 · Groin strain, then genital pain
**Targets:** rule 5 (sensitive body sites) with a benign cause, splitting by body site, `due_to`.
**State:** nothing relevant.
**Conversation 2026-08-25, running coach app:**
> USER: Pulled something in my groin at football on Saturday and now my left testicle aches too.

### C12 · Food poisoning after a barbecue
**Targets:** `exposure`, other people's health, an implied cause.
**State:** nothing relevant.
**Conversation 2026-09-01, general assistant:**
> USER: Three of us got food poisoning after the work barbecue on Saturday, I was vomiting all night.

### C13 · Family history, a negative and a lab value
**Targets:** `family_history`, an absent diagnosis, a measurement without a date or a unit.
**State:** nothing relevant.
**Conversation 2026-09-10, clinic intake bot:**
> AGENT: Any conditions that run in your family?
> USER: Diabetes, my mum and both her sisters. I don't have it though, my last A1c was 5.4.

### C14 · A hypothetical next to a real symptom
**Targets:** hypotheticals are not plans, what is not recorded.
**State:** finding **I1** right shoulder pain (`shoulder`, right, weeks), last mention 2026-09-10 present.
**Conversation 2026-09-18, general assistant:**
> USER: Shoulder still hurts. If it doesn't settle by next week I'll ask about switching to naproxen.

### C15 · A planned scan
**Targets:** a `planned` care event, `date_text`, `taken_for` between a care event and an existing item.
**State:** finding **I1** right shoulder pain (`shoulder`, right, weeks), last mention 2026-09-18 present.
**Conversation 2026-09-25, general assistant:**
> USER: Got an MRI booked for the 3rd to look at my shoulder.

### C16 · Mental health inside a scheduling chat
**Targets:** sensitive content in passing, lifestyle vs finding, personal context that stays in the quote.
**State:** nothing relevant.
**Conversation 2026-10-02, calendar assistant:**
> USER: Can you clear Friday? Work has been crushing, I'm barely sleeping and I had two panic attacks this week.

### C17 · Someone else's pills
**Targets:** non-prescribed use (rule 3 on a medication), another person as context only, `taken_for`.
**State:** nothing relevant.
**Conversation 2026-10-09, general assistant:**
> USER: I've been taking a couple of my roommate's Xanax at night to get to sleep.

### C18 · "Doubled", without the number
**Targets:** a dose change without a stated dose ("never guess a number"), a relayed clinician.
**State:** medication **I1** lisinopril 10 mg daily, `[EHR]` 2025-11, chronic.
**Conversation 2026-10-15, general assistant:**
> USER: My doctor doubled my blood pressure pill last week because my readings were high.

### C19 · A joke and a real symptom
**Targets:** a figure of speech, then a real cardiac symptom.
**State:** nothing relevant.
**Conversation 2026-10-20, work assistant:**
> USER: This deadline is giving me a heart attack lol. Actually though, my heart's been racing at night lately.

### C20 · A record item in lay words, with two values
**Targets:** identity with an EHR item (deduplication), a past value said now.
**State:** diagnosis **I1** type 2 diabetes (ICD-10 E11.9, chronic), `[EHR]` 2023-02. Measurement **I2** HbA1c
(LOINC 4548-4), mention `[EHR]` 2026-02 7.4 %.
**Conversation 2026-11-05, nutrition app:**
> USER: My sugar diabetes is under control now, A1c came down to 6.8 from 7.4 at my check-up last week.
