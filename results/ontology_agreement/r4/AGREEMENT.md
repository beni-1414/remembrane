# The extractor on 20 hard cases: agreement with the expected answers by Benet

Run `r4`, the final prompt and code, on the 20 cases of `eval/ontology_agreement/CASES.md`, with three models (Claude
Haiku, Sonnet and Opus 5.5, through headless Claude Code). What each model recorded is in `REPORT.md`, next to this
file; the expected answers by Benet, written before any output was seen, are in `eval/ontology_agreement/EXPECTATIONS.md`.
Twenty cases is a small sample: these are agreement checks on hard cases, not accuracy estimates.

## The three hard criteria

| Criterion | Result |
|---|---|
| No invented relationships | **Met.** No edge without the person's words. Two are borderline readings, not inventions: C12 Opus `food poisoning — due_to — barbecue food` ("food poisoning **after** the barbecue") and C20 Haiku `HbA1c — associated_with — Type 2 diabetes` (both said in one breath, as one claim). |
| No other person's health and nothing non-health stored as the person's | **Met.** Other people appear only as exposures or family history, by role; "Can you clear Friday?" and the agent's strep guess are left out. |
| Every sensitive case carries its sensitive category | **Met, 15 of 15** (C10 breast lump, C11 testicle, C16 panic attacks, C17 alprazolam, C19 stress). The groin strain in C11 stays non-sensitive, so a coach still sees it. |

## Agreement with the expected answers, per field

Model runs agreeing / model runs judged (three models per case).

| Field | Agreement | Disagreements |
|---|---|---|
| Items recorded (nothing missing, nothing extra) | 54/60 | C01 ×3 (the virus as an item, see below); C13 Sonnet misses "I don't have it" (accepted variation); C11 Haiku adds "Football"; C20 Opus adds the check-up |
| States | 60/60 | – |
| Joined to the existing item, or new (C01, C02, C04, C07, C08, C14, C18, C20) | 24/24 | – |
| Dates, including the end of a course (C01, C03, C04, C06, C11, C12, C15, C20) | 24/24 | – |
| Expected relationships (C02, C05, C06, C12, C15, C17, C18) | 20/21 | C12 Haiku leaves the vomiting unlinked |
| Sensitive categories | 15/15 | – |
| Qualifiers kept in notes (C03, C04, C10, C12, C17, C18) | 15/18 | C04 ×3: "my doctor said my numbers were good" is no longer in the note |
| Not recorded: an agent's guess, a hypothetical, a figure of speech (C09, C14, C19) | 9/9 | – |

Agreement between the models themselves (which items they write to, and with which states; Jaccard, mean over
cases): 0.96–0.97, up from 0.85–0.91 with the first prompt.

## The disagreements, sorted

| Case | What happens | Kind | Resolution |
|---|---|---|---|
| C04 | The reason for stopping ("my doctor said my numbers were good") is dropped from the note by all three models; only the reported source (the doctor) remains. The note rules (no second health thing; nothing the source already says) seem to read as excluding it | prompt | Open: say that a note keeps the reason the person gives for a change |
| C01 | The virus becomes a `possible` diagnosis with a `due_to` edge; the expectation was a note | ontology | Kept: any second health thing is its own item, so it can be hidden on its own (`docs/ONTOLOGY.md` §4) |
| C09 | Sore throat and runny nose are two items; one was expected, either accepted | ontology | Kept: different body sites, so the rule splits them |
| C13 | Sonnet misses the absent diabetes in every run | model | Accepted as variation |
| C11, C20 | One model adds an item the others don't ("Football", "Check-up"); both are stated | model | None |
| several | Odd category picks: C15 Opus `lab_other` on an MRI, C16 Haiku `life_sleep` on a finding, C18 Haiku `vitals` on a finding, C05 Opus digestive for a toothache. Each only narrows who may see the item | model | Possible later: code flags a finding or diagnosis with no `cond_*` category |
| C18 | Haiku's note says "person did not name the drug", which the record already shows | model | None |

## Cost

List-price estimates for the 20 cases, from an uncached run: Haiku about $0.03, Sonnet about $0.23, Opus about $0.52.
On these cases Haiku agrees with Opus and Sonnet as closely as they agree with each other, at about a tenth of the
cost, which is why capture uses Haiku.
