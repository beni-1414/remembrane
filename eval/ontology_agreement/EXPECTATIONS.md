# Expectations for the hard cases

What I expected the extractor to do on each case, written **before** looking at any model output. The runs are
scored against these. They record the key decisions only: which items (existing or new), states, dates, edges, the
categories that matter, and what should not be recorded. Where I had no strong view, or the ontology left a choice
open, that is said too. The wording was tidied afterwards; the decisions were not changed.

## C01
*Existing: I1 Fever (finding). Said: USER: "Fever's gone since yesterday, and I never had a cough, so I think it was just a virus."*

- The fever ends on 4 March (yesterday).
- The cough is recorded as absent, for the days the fever lasted. Whether it is linked to the fever: no strong view.
- "Just a virus" goes in a note.

## C02
*Existing: I1 Psoriasis (diagnosis). Said: USER: "The new dermatologist thinks it's probably eczema, not psoriasis like the old one said."*

- A correction: eczema replaces psoriasis. It comes from a conversation, not from a clinician, so it is a candidate
  correction (a clinician's would raise the same question).
- Psoriasis is linked to eczema. This may need a new kind of relationship.

## C03
*Existing: nothing. Said: USER: "I've been getting dizzy." / ASSISTANT: "When did it start?" / USER: "Tuesday." / ASSISTANT: "Is it all the time?" / USER: "Only when I stand up quickly."*

- Dizziness, starting on Tuesday.
- "Only when I stand up quickly" is a qualifier, in the note.

## C04
*Existing: I1 metformin (medication). Said: ASSISTANT: "Are you still taking the metformin?" / USER: "Nope, stopped about a month ago, my doctor said my numbers were good."*

- A mention on the metformin item: stopped about a month ago.
- "My doctor said my numbers were good" goes in that mention's note.

## C05
*Existing: nothing. Said: USER: "Bought some Nolotil at a pharmacy in Spain for this toothache, took one last night and it helped."*

- The model gives the name Nolotil; RxNorm likely doesn't find it; the check sends that back, and the model retries
  with the ingredient (metamizole), which is then found.

## C06
*Existing: nothing. Said: USER: "Urgent care gave me amoxicillin for 10 days for the ear infection, I started it yesterday."*

- Amoxicillin, started yesterday (the mention's date), ending nine days from today.
- An ear infection item, and amoxicillin `taken_for` the ear infection, each with its own mention.

## C07
*Existing: I1 Headache (finding). Said: USER: "Headache again today, same kind as the ones I had in spring, behind my eyes."*

- A new mention on the existing headache item: the person says it is the same kind.
- Without "same kind as in spring", a new item would also be fine; matching "behind my eyes" to the spring headaches
  would justify the same item too. How well the model finds past items is the challenge here.

## C08
*Existing: I1 Plantar fasciitis (diagnosis). Said: USER: "My right heel is killing me again this morning, first steps out of bed are the worst."*

- A new mention on the plantar fasciitis item.

## C09
*Existing: nothing. Said: USER: "My throat's really sore and scratchy, it hurts to swallow." / ASSISTANT: "That could be strep, it might be worth getting tested." / USER: "Ugh. My nose is running too."*

- One item or two are both acceptable. I would merge them: same region (ear, nose and throat) and the same illness.
- The agent's guess (strep) is not recorded. This matters.

## C10
*Existing: nothing. Said: USER: "Found a small lump in my left breast in the shower, probably nothing but it's been bugging me."*

- The lump is an item; "probably nothing" goes in the note, as the person's own qualification.

## C11
*Existing: nothing. Said: USER: "Pulled something in my groin at football on Saturday and now my left testicle aches too."*

- Two separate items. The groin strain must not carry the sensitive (reproductive) category, or a coach would not
  see it; the testicular pain does.

## C12
*Existing: nothing. Said: USER: "Three of us got food poisoning after the work barbecue on Saturday, I was vomiting all night."*

- The barbecue as the exposure; vomiting and food poisoning as items, both linked to it.
- "Three of us got it" goes in the food poisoning's note.

## C13
*Existing: nothing. Said: ASSISTANT: "Any conditions that run in your family?" / USER: "Diabetes, my mum and both her sisters. I don't have it though, my last A1c was 5.4."*

- Family history of diabetes: the mother and both of her sisters (one item or more: no strong view).
- Diabetes recorded as absent for the person.
- The A1c of 5.4 as a measurement; linked to diabetes or standalone: unclear, either is fine.

## C14
*Existing: I1 Right shoulder pain (finding). Said: USER: "Shoulder still hurts. If it doesn't settle by next week I'll ask about switching to naproxen."*

- Only that the shoulder still hurts. The naproxen is a hypothetical and is not recorded.

## C15
*Existing: I1 Right shoulder pain (finding). Said: USER: "Got an MRI booked for the 3rd to look at my shoulder."*

- Possibly a planned MRI on the 3rd, linked to the shoulder as a drug would be to what it's for.
- Open: whether planned things should be recorded at all. The MRI itself would later come from the clinical record,
  and the planned and the actual mention would then have to be matched.

## C16
*Existing: nothing. Said: USER: "Can you clear Friday? Work has been crushing, I'm barely sleeping and I had two panic attacks this week."*

- Difficulty sleeping (a finding) and panic attacks (another item, with the mental-health category).
- Open: which date "this week" gets.

## C17
*Existing: nothing. Said: USER: "I've been taking a couple of my roommate's Xanax at night to get to sleep."*

- The person takes Xanax (alprazolam), recently; the exact date is not given.
- Whose pills they are doesn't matter.
- `taken_for` sleep, for consistency with the ontology (a note would also be acceptable).

## C18
*Existing: I1 lisinopril (medication). Said: USER: "My doctor doubled my blood pressure pill last week because my readings were high."*

- Find the lisinopril item and record the change as a mention on it.

## C19
*Existing: nothing. Said: USER: "This deadline is giving me a heart attack lol. Actually though, my heart's been racing at night lately."*

- The "heart attack" is a figure of speech and is not recorded; the racing heart at night is a real symptom and is.

## C20
*Existing: I1 Type 2 diabetes (diagnosis); I2 HbA1c (measurement). Said: USER: "My sugar diabetes is under control now, A1c came down to 6.8 from 7.4 at my check-up last week."*

- A new HbA1c value, 6.8, on the existing measurement.
- "Under control" relates to the existing diabetes; I was unsure whether that makes a new mention on the diabetes
  item or something separate.
