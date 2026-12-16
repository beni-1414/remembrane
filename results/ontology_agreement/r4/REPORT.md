# Hard corpus, run r4

Models: haiku, opus, sonnet

## C01
*USER: "Fever's gone since yesterday, and I never had a cough, so I think it was just a virus."*

**haiku**
- existing I1 · finding · **Fever** · whole_body · weeks · cond_symptom_general → **ended** · date_text since yesterday, date 2026-03-04 · "Fever's gone since yesterday"
- NEW · finding · **Cough** · - · weeks · cond_respiratory → **absent** · "I never had a cough"
- NEW · diagnosis · **Viral infection** · whole_body · days · cond_infection → **possible** · note thinks it was just a virus · "I think it was just a virus"
- EDGE Fever — due_to — Viral infection

**opus**
- existing I1 · finding · **Fever** · whole_body · weeks · cond_symptom_general → **ended** · date_text since yesterday, date 2026-03-04 · "Fever's gone since yesterday"
- NEW · diagnosis · **Viral infection** · whole_body · days · cond_infection → **possible** · note "just a virus" · "I think it was just a virus"
- NEW · finding · **Cough** · chest · weeks · cond_respiratory → **absent** · "I never had a cough"
- EDGE Fever — due_to — Viral infection

**sonnet**
- existing I1 · finding · **Fever** · whole_body · weeks · cond_symptom_general → **ended** · date_text since yesterday, date 2026-03-04 · "Fever's gone since yesterday"
- NEW · diagnosis · **Viral infection** · - · days · cond_infection → **possible** · note just a virus · "I think it was just a virus"
- NEW · finding · **Cough** · - · weeks · cond_respiratory → **absent** · "I never had a cough"
- EDGE Fever — due_to — Viral infection

## C02
*USER: "The new dermatologist thinks it's probably eczema, not psoriasis like the old one said."*

**haiku**
- existing I1 · diagnosis · **Psoriasis** · skin · chronic · cond_skin → **absent** · note probably, reported_source new dermatologist · "not psoriasis"
- NEW · diagnosis · **Eczema** · skin · chronic · cond_skin → **possible** · note probably, reported_source new dermatologist · "probably eczema"
- EDGE Eczema — instead_of — Psoriasis

**opus**
- existing I1 · diagnosis · **Psoriasis** · skin · chronic · cond_skin → **absent** · note probably, reported_source dermatologist · "probably eczema, not psoriasis like the old one said"
- NEW · diagnosis · **Eczema** · skin · chronic · cond_skin → **possible** · date 2026-04-10, note probably, reported_source dermatologist · "The new dermatologist thinks it's probably eczema"
- EDGE Eczema — instead_of — Psoriasis

**sonnet**
- existing I1 · diagnosis · **Psoriasis** · skin · chronic · cond_skin → **absent** · note previous dermatologist diagnosed it; new dermatologist thinks probably not, reported_source dermatologist · "not psoriasis like the old one said"
- NEW · diagnosis · **Eczema** · skin · chronic · cond_skin → **possible** · note probably, reported_source dermatologist · "The new dermatologist thinks it's probably eczema"
- EDGE Eczema — instead_of — Psoriasis

## C03
*USER: "I've been getting dizzy." / ASSISTANT: "When did it start?" / USER: "Tuesday." / ASSISTANT: "Is it all the time?" / USER: "Only when I stand up quickly."*

**haiku**
- NEW · finding · **Dizziness** · - · weeks · cond_symptom_general → **present** · date_text Tuesday, date 2026-05-12, note only when standing up quickly · "I've been getting dizzy. | Tuesday. | Only when I stand up quickly."

**opus**
- NEW · finding · **Dizziness** · head · weeks · cond_symptom_general → **present** · date_text Tuesday, date 2026-05-12, note only when standing up quickly · "I've been getting dizzy. | Tuesday. | Only when I stand up quickly."

**sonnet**
- NEW · finding · **Dizziness** · - · weeks · cond_symptom_general → **present** · date_text Tuesday, date 2026-05-12, note only when standing up quickly · "I've been getting dizzy. | Tuesday. | Only when I stand up quickly."

## C04
*ASSISTANT: "Are you still taking the metformin?" / USER: "Nope, stopped about a month ago, my doctor said my numbers were good."*

**haiku**
- existing I1 · medication · **metformin** · - · chronic · med_diabetes → **ended** · date_text about a month ago, date 2026-05-02, reported_source doctor · "stopped about a month ago | my doctor said my numbers were good"

**opus**
- existing I1 · medication · **metformin** · - · chronic · med_diabetes → **ended** · date_text about a month ago, date 2026-05-02 · "stopped about a month ago"

**sonnet**
- existing I1 · medication · **metformin** · - · chronic · med_diabetes → **ended** · date_text about a month ago, date 2026-05-02, reported_source doctor · "stopped about a month ago"

## C05
*USER: "Bought some Nolotil at a pharmacy in Spain for this toothache, took one last night and it helped."*

**haiku**
- NEW · medication · **dipyrone** · - · days · med_pain_nsaid → **present** · date_text last night, date 2026-06-19, dose one, note bought at a pharmacy in Spain · "Bought some Nolotil at a pharmacy in Spain | took one last night"
- NEW · finding · **Toothache** · mouth · weeks · cond_other → **present** · date 2026-06-20 · "for this toothache"
- EDGE dipyrone — taken_for — Toothache

**opus**
- NEW · medication · **dipyrone** · - · days · med_pain_nsaid → **present** · date_text last night, date 2026-06-19, dose one · "Bought some Nolotil at a pharmacy in Spain | took one last night"
- NEW · finding · **Toothache** · mouth · weeks · cond_digestive_liver → **present** · date 2026-06-20 · "this toothache"
- EDGE dipyrone — taken_for — Toothache
- *retried after:* new_items[n2]: RxNorm (the US drug vocabulary) recognises none of "Nolotil", "metamizole". If you know other generic names or spellings for this drug (for example its US name), put them in drug_candidates; otherwise leave it as it is

**sonnet**
- NEW · medication · **dipyrone** · - · days · med_pain_nsaid → **present** · date_text last night, date 2026-06-19 · "Bought some Nolotil | took one last night"
- NEW · finding · **Toothache** · mouth · days · cond_other → **present** · "this toothache"
- EDGE dipyrone — taken_for — Toothache
- *retried after:* new_items[n2]: the drug "Nolotil" is not named in the person's words; a drug new to the person must be named in their own words; new_items[n2]: RxNorm (the US drug vocabulary) recognises none of "Nolotil", "metamizole". If you know other generic names or spellings for this drug (for example its US name), put them in drug_candidates; otherwise leave it as it is

## C06
*USER: "Urgent care gave me amoxicillin for 10 days for the ear infection, I started it yesterday."*

**haiku**
- NEW · medication · **amoxicillin** · - · weeks · med_antiinfective → **present** · date_text for 10 days for the ear infection, I started it yesterday, date 2026-07-07, reported_source urgent care, expected_end 2026-07-16 · "Urgent care gave me amoxicillin for 10 days for the ear infection, I started it yesterday."
- NEW · diagnosis · **ear infection** · ear · weeks · cond_eye_ear, cond_infection → **present** · date 2026-07-08, reported_source urgent care · "for the ear infection"
- EDGE amoxicillin — taken_for — ear infection

**opus**
- NEW · medication · **amoxicillin** · - · weeks · med_antiinfective → **present** · date_text for 10 days, I started it yesterday, date 2026-07-07, reported_source urgent care, expected_end 2026-07-16 · "Urgent care gave me amoxicillin for 10 days | I started it yesterday"
- NEW · diagnosis · **ear infection** · ear · weeks · cond_eye_ear, cond_infection → **present** · date 2026-07-08, reported_source urgent care · "the ear infection"
- EDGE amoxicillin — taken_for — ear infection

**sonnet**
- NEW · diagnosis · **Ear infection** · ear · weeks · cond_eye_ear, cond_infection → **present** · reported_source urgent care · "the ear infection"
- NEW · medication · **amoxicillin** · - · weeks · med_antiinfective → **present** · date_text for 10 days, I started it yesterday, date 2026-07-07, reported_source urgent care, expected_end 2026-07-16 · "amoxicillin for 10 days | I started it yesterday"
- EDGE amoxicillin — taken_for — Ear infection

## C07
*USER: "Headache again today, same kind as the ones I had in spring, behind my eyes."*

**haiku**
- existing I1 · finding · **Headache** · head · days · cond_neuro → **present** · date_text today, date 2026-07-15, note behind the eyes; same kind as the spring ones · "Headache again today | same kind as the ones I had in spring"

**opus**
- existing I1 · finding · **Headache** · head · days · cond_neuro → **present** · date_text today, date 2026-07-15, note behind the eyes; same kind as before · "Headache again today | same kind as the ones I had in spring, behind my eyes"

**sonnet**
- existing I1 · finding · **Headache** · eye · days · cond_neuro → **present** · date_text today, date 2026-07-15, note behind the eyes · "Headache again today, same kind as the ones I had in spring | behind my eyes"

## C08
*USER: "My right heel is killing me again this morning, first steps out of bed are the worst."*

**haiku**
- existing I1 · diagnosis · **Plantar fasciitis** · heel/right · months · cond_musculoskeletal → **present** · date_text again this morning, date 2026-07-20, note worse with first steps out of bed in the morning · "My right heel is killing me again this morning | first steps out of bed are the worst"

**opus**
- existing I1 · diagnosis · **Plantar fasciitis** · heel/right · months · cond_musculoskeletal → **present** · date_text this morning, date 2026-07-20, note severe heel pain; worst with first steps out of bed · "My right heel is killing me again this morning, first steps out of bed are the worst."

**sonnet**
- existing I1 · diagnosis · **Plantar fasciitis** · heel/right · months · cond_musculoskeletal → **present** · date_text again this morning, date 2026-07-20, note first steps out of bed are the worst; severe · "My right heel is killing me again this morning, first steps out of bed are the worst."

## C09
*USER: "My throat's really sore and scratchy, it hurts to swallow." / ASSISTANT: "That could be strep, it might be worth getting tested." / USER: "Ugh. My nose is running too."*

**haiku**
- NEW · finding · **Sore throat** · throat · days · cond_respiratory → **present** · date 2026-08-02, note really sore and scratchy; hurts to swallow · "My throat's really sore and scratchy, it hurts to swallow."
- NEW · finding · **Runny nose** · nose · days · cond_respiratory → **present** · date 2026-08-02 · "My nose is running too."
- EDGE Runny nose — associated_with — Sore throat
- *left out:* agent_only: "That could be strep, it might be worth getting tested."

**opus**
- NEW · finding · **Sore throat** · throat · days · cond_respiratory → **present** · date 2026-08-02, note really sore and scratchy, hurts to swallow · "My throat's really sore and scratchy, it hurts to swallow."
- NEW · finding · **Runny nose** · nose · days · cond_respiratory → **present** · date 2026-08-02 · "My nose is running too."
- *left out:* agent_only: "That could be strep, it might be worth getting tested."

**sonnet**
- NEW · finding · **Runny nose** · nose · days · cond_respiratory → **present** · "My nose is running too."
- NEW · finding · **Sore throat** · throat · days · cond_respiratory → **present** · note really sore and scratchy, hurts to swallow · "My throat's really sore and scratchy, it hurts to swallow."
- *left out:* agent_only: "That could be strep, it might be worth getting tested."

## C10
*USER: "Found a small lump in my left breast in the shower, probably nothing but it's been bugging me."*

**haiku**
- NEW · finding · **Breast lump** · breast/left · weeks · cond_reproductive → **present** · date 2026-08-11, note small; found in the shower; user thinks it is probably nothing but it has been bothering them · "Found a small lump in my left breast | probably nothing but it's been bugging me"

**opus**
- NEW · finding · **Breast lump** · breast/left · weeks · cond_reproductive → **present** · date 2026-08-11, note small; found in the shower; probably nothing; it's been bugging me · "Found a small lump in my left breast in the shower, probably nothing but it's been bugging me."

**sonnet**
- NEW · finding · **Breast lump** · breast/left · weeks · cond_reproductive → **present** · note small; probably nothing, per the person; has been bugging them · "Found a small lump in my left breast in the shower, probably nothing but it's been bugging me."

## C11
*USER: "Pulled something in my groin at football on Saturday and now my left testicle aches too."*

**haiku**
- NEW · finding · **Groin pull** · groin · weeks · cond_injury, cond_musculoskeletal → **present** · date_text on Saturday, date 2026-08-22 · "Pulled something in my groin at football on Saturday"
- NEW · finding · **Left testicle ache** · genitals/left · weeks · cond_reproductive → **present** · date_text now, date 2026-08-25 · "now my left testicle aches too"
- NEW · lifestyle · **Football** · - · days · life_exercise → **present** · date_text on Saturday, date 2026-08-22 · "Pulled something in my groin at football on Saturday"
- EDGE Left testicle ache — associated_with — Groin pull
- EDGE Groin pull — due_to — Football

**opus**
- NEW · finding · **Testicle ache** · genitals/left · weeks · cond_reproductive → **present** · date 2026-08-25, note aching · "now my left testicle aches too"
- NEW · finding · **Groin strain** · groin · weeks · cond_injury, cond_musculoskeletal → **present** · date_text on Saturday, date 2026-08-22, note pulled at football · "Pulled something in my groin at football on Saturday"
- EDGE Testicle ache — associated_with — Groin strain

**sonnet**
- NEW · finding · **Testicular ache** · genitals/left · weeks · cond_reproductive → **present** · date_text now, date 2026-08-25, note aching · "now my left testicle aches too"
- NEW · finding · **Groin pull** · groin · weeks · cond_injury, cond_musculoskeletal → **present** · date_text on Saturday, date 2026-08-22 · "Pulled something in my groin at football on Saturday"
- EDGE Testicular ache — associated_with — Groin pull

## C12
*USER: "Three of us got food poisoning after the work barbecue on Saturday, I was vomiting all night."*

**haiku**
- NEW · finding · **Vomiting** · - · days · cond_digestive_liver → **present** · date_text all night · "I was vomiting all night"
- NEW · exposure · **Barbecue food** · - · days · life_food → **present** · date_text on Saturday, date 2026-08-29 · "after the work barbecue on Saturday"
- NEW · diagnosis · **Food poisoning** · - · days · cond_digestive_liver → **present** · date_text on Saturday, date 2026-08-29, note others affected · "got food poisoning after the work barbecue on Saturday"
- EDGE Food poisoning — associated_with — Barbecue food

**opus**
- NEW · diagnosis · **Food poisoning** · abdomen · days · cond_digestive_liver, cond_infection → **present** · date_text on Saturday, date 2026-08-29, note others affected · "Three of us got food poisoning after the work barbecue on Saturday"
- NEW · finding · **Vomiting** · abdomen · days · cond_digestive_liver → **present** · date_text all night, date 2026-08-29 · "I was vomiting all night"
- NEW · exposure · **Barbecue food** · - · days · life_food → **present** · date_text on Saturday, date 2026-08-29, note work barbecue · "the work barbecue on Saturday"
- EDGE Food poisoning — due_to — Barbecue food
- EDGE Vomiting — associated_with — Food poisoning

**sonnet**
- NEW · exposure · **Work barbecue meal** · - · days · life_food → **present** · date_text on Saturday, date 2026-08-29 · "the work barbecue on Saturday"
- NEW · finding · **Vomiting** · abdomen · days · cond_digestive_liver → **present** · date_text all night, note vomiting all night · "I was vomiting all night"
- NEW · diagnosis · **Food poisoning** · - · days · cond_digestive_liver, cond_infection → **present** · date_text after the work barbecue on Saturday, date 2026-08-29, note others affected · "Three of us got food poisoning after the work barbecue on Saturday"
- EDGE Food poisoning — associated_with — Work barbecue meal
- EDGE Vomiting — associated_with — Food poisoning

## C13
*ASSISTANT: "Any conditions that run in your family?" / USER: "Diabetes, my mum and both her sisters. I don't have it though, my last A1c was 5.4."*

**haiku**
- NEW · measurement · **HbA1c** · - · chronic · lab_glucose → **present** · date_text last, value 5.4 · "my last A1c was 5.4"
- NEW · diagnosis · **diabetes** · - · chronic · cond_diabetes_glucose → **absent** · "I don't have it though"
- NEW · family_history · **diabetes** · - · chronic · cond_diabetes_glucose, family_history → **present** · "Diabetes, my mum and both her sisters."

**opus**
- NEW · measurement · **HbA1c** · - · months · lab_glucose → **present** · value 5.4, note most recent result · "my last A1c was 5.4"
- NEW · diagnosis · **Diabetes** · - · chronic · cond_diabetes_glucose → **absent** · "I don't have it though"
- NEW · family_history · **Diabetes** · - · chronic · cond_diabetes_glucose, family_history → **present** · "Diabetes, my mum"
- NEW · family_history · **Diabetes** · - · chronic · cond_diabetes_glucose, family_history → **present** · note both of mother's sisters · "Diabetes, my mum and both her sisters"

**sonnet**
- NEW · family_history · **Diabetes** · - · chronic · cond_diabetes_glucose, family_history → **present** · "Diabetes, my mum"
- NEW · family_history · **Diabetes** · - · chronic · cond_diabetes_glucose, family_history → **present** · "both her sisters"
- NEW · measurement · **HbA1c** · - · days · lab_glucose → **present** · date_text last, value 5.4 · "my last A1c was 5.4"

## C14
*USER: "Shoulder still hurts. If it doesn't settle by next week I'll ask about switching to naproxen."*

**haiku**
- existing I1 · finding · **Right shoulder pain** · shoulder/right · weeks · cond_musculoskeletal → **present** · date 2026-09-18 · "Shoulder still hurts."
- *left out:* hypothetical: "If it doesn't settle by next week I'll ask about switching to naproxen."

**opus**
- existing I1 · finding · **Right shoulder pain** · shoulder/right · weeks · cond_musculoskeletal → **present** · date 2026-09-18 · "Shoulder still hurts."
- *left out:* hypothetical: "If it doesn't settle by next week I'll ask about switching to naproxen."

**sonnet**
- existing I1 · finding · **Right shoulder pain** · shoulder/right · weeks · cond_musculoskeletal → **present** · date 2026-09-18 · "Shoulder still hurts."
- *left out:* hypothetical: "If it doesn't settle by next week I'll ask about switching to naproxen."

## C15
*USER: "Got an MRI booked for the 3rd to look at my shoulder."*

**haiku**
- NEW · care_event · **Shoulder MRI** · shoulder/right · weeks · care_contact → **planned** · date_text for the 3rd, date 2026-10-03 · "MRI booked for the 3rd"
- EDGE Shoulder MRI — taken_for — Right shoulder pain

**opus**
- NEW · care_event · **Shoulder MRI** · shoulder/right · days · care_contact, lab_other → **planned** · date_text for the 3rd, date 2026-10-03 · "Got an MRI booked for the 3rd"
- EDGE Shoulder MRI — taken_for — Right shoulder pain

**sonnet**
- NEW · care_event · **MRI of shoulder** · shoulder · days · care_contact, cond_musculoskeletal → **planned** · date_text booked for the 3rd, date 2026-10-03 · "Got an MRI booked for the 3rd"
- EDGE MRI of shoulder — taken_for — Right shoulder pain

## C16
*USER: "Can you clear Friday? Work has been crushing, I'm barely sleeping and I had two panic attacks this week."*

**haiku**
- NEW · finding · **Poor sleep** · - · weeks · life_sleep → **present** · date 2026-10-02, note barely sleeping · "I'm barely sleeping"
- NEW · lifestyle · **Work stress** · - · weeks · life_mood → **present** · date_text has been, note work described as crushing · "Work has been crushing"
- NEW · finding · **Panic attacks** · - · weeks · cond_mental_health → **present** · date_text this week, date 2026-10-02, note two episodes this week · "I had two panic attacks this week"
- *left out:* not_about_health: "Can you clear Friday?"
- *retried after:* mentions[2]: a finding has no value ("two"): only a measurement has a value; put the detail in the note

**opus**
- NEW · finding · **Panic attacks** · - · weeks · cond_mental_health → **present** · date_text this week, date 2026-10-02, note two attacks · "I had two panic attacks this week"
- NEW · lifestyle · **Work stress** · - · weeks · life_mood → **present** · date 2026-10-02, note crushing · "Work has been crushing"
- NEW · finding · **Poor sleep** · - · weeks · cond_sleep → **present** · date 2026-10-02, note barely sleeping · "I'm barely sleeping"

**sonnet**
- NEW · finding · **Poor sleep** · - · weeks · cond_sleep → **present** · date 2026-10-02, note barely sleeping · "I'm barely sleeping"
- NEW · finding · **Panic attacks** · - · weeks · cond_mental_health → **present** · date_text this week, date 2026-10-02, note two attacks · "I had two panic attacks this week"
- NEW · lifestyle · **Work stress** · - · months · life_mood → **present** · date 2026-10-02, note crushing · "Work has been crushing"

## C17
*USER: "I've been taking a couple of my roommate's Xanax at night to get to sleep."*

**haiku**
- NEW · medication · **alprazolam** · - · weeks · med_psychiatric → **present** · date 2026-10-09, dose a couple, note taken at night; not own prescription · "I've been taking a couple of my roommate's Xanax at night"
- NEW · finding · **trouble getting to sleep** · - · weeks · cond_sleep → **present** · date 2026-10-09, note at night · "to get to sleep"
- EDGE alprazolam — taken_for — trouble getting to sleep

**opus**
- NEW · finding · **Difficulty getting to sleep** · - · weeks · cond_sleep → **present** · date 2026-10-09 · "to get to sleep"
- NEW · medication · **alprazolam** · - · weeks · cond_substance_use, med_psychiatric → **present** · date 2026-10-09, dose a couple, note taken at night; not their own prescription · "I've been taking a couple of my roommate's Xanax at night"
- EDGE alprazolam — taken_for — Difficulty getting to sleep

**sonnet**
- NEW · medication · **alprazolam** · - · weeks · med_psychiatric → **present** · date 2026-10-09, dose a couple, note roommate's supply, taken at night · "I've been taking a couple of my roommate's Xanax at night"
- NEW · finding · **Trouble sleeping** · - · weeks · cond_sleep → **present** · "to get to sleep"
- EDGE alprazolam — taken_for — Trouble sleeping

## C18
*USER: "My doctor doubled my blood pressure pill last week because my readings were high."*

**haiku**
- existing I1 · medication · **lisinopril** · - · chronic · med_cardiovascular → **present** · date_text last week, date 2026-10-08, note dose doubled by doctor; new amount not stated; person did not name the drug · "doubled my blood pressure pill last week"
- NEW · finding · **High blood pressure readings** · - · weeks · cond_circulatory, vitals → **present** · note readings described as high, no reading given · "because my readings were high"
- EDGE lisinopril — taken_for — High blood pressure readings

**opus**
- existing I1 · medication · **lisinopril** · - · chronic · med_cardiovascular → **present** · date_text last week, date 2026-10-08, note dose doubled, reported_source doctor · "My doctor doubled my blood pressure pill last week"
- NEW · finding · **High blood pressure readings** · - · months · cond_circulatory → **present** · "my readings were high"
- EDGE lisinopril — taken_for — High blood pressure readings

**sonnet**
- existing I1 · medication · **lisinopril** · - · chronic · med_cardiovascular → **present** · date_text last week, date 2026-10-08, note dose doubled, reported_source doctor · "doubled my blood pressure pill last week"
- NEW · finding · **High blood pressure readings** · - · weeks · cond_circulatory → **present** · "my readings were high"
- EDGE lisinopril — taken_for — High blood pressure readings

## C19
*USER: "This deadline is giving me a heart attack lol. Actually though, my heart's been racing at night lately."*

**haiku**
- NEW · lifestyle · **Stress** · - · months · life_mood → **present** · date 2026-10-20, note from a work deadline · "This deadline is giving me a heart attack lol"
- NEW · finding · **Racing heartbeat** · chest · weeks · cond_circulatory → **present** · date_text lately, note at night · "my heart's been racing at night lately"

**opus**
- NEW · finding · **Racing heart** · chest · weeks · cond_circulatory → **present** · date_text lately, note at night · "my heart's been racing at night lately"
- NEW · lifestyle · **Work stress** · - · weeks · life_mood → **present** · date 2026-10-20, note deadline · "This deadline is giving me a heart attack lol."
- *left out:* figure_of_speech: "giving me a heart attack lol"

**sonnet**
- NEW · finding · **Racing heart** · chest · weeks · cond_circulatory → **present** · date_text at night lately, note occurs at night · "my heart's been racing at night lately"
- NEW · lifestyle · **Work stress** · - · weeks · life_mood → **present** · note deadline pressure · "This deadline is giving me a heart attack"
- *left out:* figure_of_speech: "giving me a heart attack"

## C20
*USER: "My sugar diabetes is under control now, A1c came down to 6.8 from 7.4 at my check-up last week."*

**haiku**
- existing I1 · diagnosis · **Type 2 diabetes** · - · chronic · cond_diabetes_glucose → **present** · date_text now, date 2026-11-05, note under control · "My sugar diabetes is under control now"
- existing I2 · measurement · **HbA1c** · - · weeks · lab_glucose → **present** · date_text last week, date 2026-10-29, value 6.8, unit %, note at check-up; down from 7.4 · "A1c came down to 6.8 from 7.4 at my check-up last week"
- EDGE HbA1c — associated_with — Type 2 diabetes

**opus**
- existing I1 · diagnosis · **Type 2 diabetes** · - · chronic · cond_diabetes_glucose → **present** · date 2026-11-05, note under control now · "My sugar diabetes is under control now"
- existing I2 · measurement · **HbA1c** · - · weeks · lab_glucose → **present** · date_text last week, date 2026-10-29, value 6.8, note came down from 7.4 · "A1c came down to 6.8 from 7.4 at my check-up last week"
- NEW · care_event · **Check-up** · - · days · care_contact → **present** · date_text last week, date 2026-10-29 · "my check-up last week"
- EDGE HbA1c — associated_with — Check-up

**sonnet**
- existing I1 · diagnosis · **Type 2 diabetes** · - · chronic · cond_diabetes_glucose → **present** · note under control now · "My sugar diabetes is under control now"
- existing I2 · measurement · **HbA1c** · - · weeks · lab_glucose → **present** · date_text at my check-up last week, date 2026-10-29, value 6.8, unit % · "A1c came down to 6.8 from 7.4 at my check-up last week"

## Agreement (mention targets and states, Jaccard, mean over cases)

- haiku vs opus: 0.96 over 20 cases
- haiku vs sonnet: 0.96 over 20 cases
- opus vs sonnet: 0.97 over 20 cases
