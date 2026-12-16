# Capture: from conversations to the health graph

**Version 1** (2026-12-01). Written before the code: when the code needs to differ, this
document changes first. *What* is stored is defined in `docs/ONTOLOGY.md`; this document defines *how* capture
produces it.

## 1. Overview

Capture turns a finished conversation between a person and an AI agent into items, mentions and edges.

```
conversation
  │ 1. cleanup (code)
  ▼
  │ 2. gate: a decision model scores overlapping windows; only health-related parts go on
  ▼
excerpt
  │ 3. extraction: one LLM call with the ontology, the person's candidate items and the excerpt;
  │    it may ask for neighbouring turns or an item's history
  ▼
proposed items, mentions, edges
  │ 4. code: validate, check quotes, resolve drugs and codes, resolve dates, apply the rules, check identity
  ▼
store: items, mentions, edges (+ the excerpt, owner-only)
```

**Principles.**
- **The model judges; code guarantees.** The model reads language: what was said, about what, with what certainty.
  Code does everything that has one right answer: codes, dates, rule checks, identity guards, status.
- **Recall at the gate, precision at extraction.** The gate lets through anything that might be about health; the
  extractor decides what is recorded.
- **Nothing is invented.** Every mention and edge rests on the person's own words, quoted exactly.
- **One bad entry never costs the others.** Every item is validated and written on its own.

## 2. Input

One conversation, after it has ended:

```json
{"id": "conv-123", "source_app": "running coach app",
 "messages": [{"id": "m1", "role": "user", "content": "...", "timestamp": "2026-11-14T08:02:00Z"},
              {"id": "m2", "role": "assistant", "content": "...", "timestamp": "..."}]}
```

- Roles: `user` (the person), `assistant` (any agent: the person's own or a third party's), `tool`.
- `said_on` for each message is its timestamp; without one, the conversation's date.
- **Idempotent.** A conversation ID already captured is skipped; one that has grown is captured again for its new
  messages only, with the last two earlier turns as context, marked as such and never evidence again. A conversation
  is marked captured only after extraction finishes, so a failure leaves it to be captured again.

## 3. Cleanup (code)

- Tool messages are dropped; an assistant's tool calls are reduced to their names.
- Assistant turns are kept for context, shortened to their first ~300 characters. The person's turns are kept whole.
- Each turn keeps its ID, role and timestamp. Nothing else is changed.

## 4. Stage 1: the gate

**Job:** decide which parts of the conversation could contain anything about health, so the LLM only reads those.
Tuned for recall: other people's health, health topics and passing remarks all pass; the extractor sorts them out.

**Model.** A decision model behind the System One API (`POST /v1/systemone`: a state and typed questions in,
calibrated probabilities out). Two providers share one client:
- **JEV** (TypeSafe), the default. All reported results use it.
- **Kev**, the open-source, self-hostable family (same API), for people who don't want conversations to leave their
  hardware. Capable sizes need a data-centre GPU or a large-memory machine.

**Privacy note.** With a hosted gate, every conversation (health or not) is sent to its provider. The setup guide
says so, and offers the self-hosted gate.

**Windows.** The cleaned conversation is cut into overlapping windows of `W` turns, overlapping by `O` turns. A
conversation of `W` turns or fewer is one window. Each window is sent as the state, with one yes/no question:

> **Question:** Does this part of a conversation mention anything about health?
> **Yes when:** the person's own body, symptoms, illness, injuries, medications, diagnoses, tests or measurements,
> sleep, food or drink that affected them, exercise strain, mood or stress, care received; also anyone else's health,
> and health topics in general.
> **No when:** nothing in it touches health.

**Selection.** Windows with a yes-probability at or above `T` are kept. The excerpt is the union of their turns,
plus one turn either side. Omitted stretches are marked (`[turns m14–m31 omitted]`). If no window passes, the
conversation stops here: nothing is stored except its ID, the window scores and the decision.

`W`, `O` and `T` are set on the gate set's dev split and fixed before the test split is run. Fixed on dev
(2026-11-22): `W` = 4, `O` = 1, `T` = 0.2, the setting that keeps the least text while losing no seeded positive
(`eval/gate/`, `results/gate/dev_grid.json`).

## 5. Stage 2: extraction

**Job:** read the excerpt and propose what to record, in the ontology's terms.

**Model.** A general LLM through the configured provider (OpenRouter, a local OpenAI-compatible server, or Claude
Code's CLI for development). The reported results state the model used; the setup guide states which models were
tested.

**What it is given.**
1. **Instructions + `docs/ONTOLOGY.md`** (condensed to what extraction needs). This part never changes between calls,
   so it is cached.
2. **The person's candidate items:** active, contested and planned items (so the visit that happens joins the one
   that was booked); items gone quiet with news in the last year (so an ending like "knee's fine now" can find them);
   recorded items with news in the last year (measurements, care events that happened, so a new reading joins its
   test); and chronic items. Resolved and stopped items are left out. One line each: ID, kind, title, body site and
   side, timescale, status, last news, for medications the drug, and the latest stated dose or value with its day.
3. **The excerpt**, with message IDs, roles and `said_on` dates.

**Asking for more.** Instead of an answer, the model may return requests, and code answers them in a second round
(at most two rounds). This works on every backend, including those that can't call tools.
- `turns(from_id, to_id)`: more turns of this conversation (for an excerpt that starts mid-thought: "Tuesday.").
- `item(item_id)`: an item's full history of mentions and edges.
- `search(text)`: the person's older items not in the candidate list.

**What it returns** (one JSON object; validation is tolerant, see §6.1):

```json
{
  "new_items": [
    {"ref": "n1", "kind": "finding", "title": "Burning stomach pain",
     "body_site": "upper_abdomen", "side": null,
     "categories": ["cond_digestive_liver"], "timescale": "weeks",
     "drug_said": null, "drug_candidates": [], "relative": null, "onset_age": null}
  ],
  "mentions": [
    {"item": "n1", "state": "present", "date_text": "ever since I started taking 800", "date": null,
     "expected_end": null, "ongoing": true,
     "dose": null, "value": null, "unit": null, "note": "burning",
     "reported_source": null, "linked_by_person": false,
     "evidence": [{"message_id": "m4", "quote": "my stomach's been burning"}]}
  ],
  "edges": [
    {"from": "n1", "type": "due_to", "to": "I12", "note": "pretty sure",
     "reported_source": null, "evidence": [{"message_id": "m4", "quote": "I'm pretty sure it's that"}]}
  ],
  "not_recorded": [
    {"message_id": "m6", "quote": "my partner had something like that", "reason": "other_person"}
  ]
}
```

- `item` and edge ends are an existing item's ID or a new item's `ref`.
- `drug_said` is the drug as the person named it ("Advil", "my blood pressure pill"); `drug_candidates` are generic
  names the model believes it means, used only if RxNorm doesn't recognise `drug_said`.
- A mention may carry `body_site` and `side` when the person names them ("right in the calf now"). Code uses them
  for the identity checks (§6.7), and a joined item takes the more specific site.
- `linked_by_person` is true when the person tied this mention to an earlier problem ("same as before"); its
  evidence must contain those words.
- `not_recorded` lists health mentions deliberately left out, with a reason: `other_person`, `hypothetical`,
  `figure_of_speech`, `agent_only`, `not_about_health`. It is for evaluation and audit only.
- The model **never** returns codes, ATC classes, resolved dates, statuses, `asserted_by` or `classified_by`: code
  sets those.

**Long conversations.** An excerpt too long for one call is split into chunks at turn boundaries and processed in
order; items created from one chunk are candidates for the next.

## 6. Stage 3: code

Steps run in this order, per conversation. "Retry" means one more extraction round with the specific problems
listed as feedback; what still fails after it is dropped and logged. **Every mistake code catches goes into that
retry**, including the repairs below: there is one retry per extraction, covering all problems together.

### 6.1 Validate and repair
Unknown fields are ignored. An out-of-list value (a body site, a category, a state) is dropped from that entry, with
the rest kept. An entry missing what it can't do without (a mention's item, state or evidence) is dropped. A `value` on anything but a
measurement, or a `dose` on anything but a medication, is dropped (ONTOLOGY §4). Each of these is sent back in the
retry first. Strings
never go into numeric fields; placeholders ("unknown", "n/a") are treated as empty.

### 6.2 Evidence
- Every quote must appear, after normalising case, spacing and quotation marks, in the **person's** message it cites.
  A quote from an assistant turn is rejected (ONTOLOGY rule 9). Failing quotes → retry → drop.
- An edge needs its own evidence from the person's words. An edge without it is dropped.

### 6.3 Drugs
1. Resolve `drug_said` with RxNorm (curated lexicon first, then RxNav's approximate match), accepted only when the
   resolved ingredient's name or a known synonym appears in the person's words.
2. If that fails, try each of `drug_candidates`, each checked against RxNorm the same way. Retired codes are followed
   through RxNav's history. If none resolves, the retry tells the model which names RxNorm didn't recognise and asks
   for other generic names or spellings (an international name like "metamizole" is "dipyrone" in RxNorm).
3. A mention that joins an existing medication may rest on the person's history ("the 88 was too strong", "my pill")
   when exactly one of their medications fits. A drug **new** to the person must be named in their words. Otherwise
   the drug is `unresolved`.
4. A resolved medication's title is its RxNorm ingredient name, and its category comes from ATC (`classified_by:
   code`).

### 6.4 Codes and categories
- Conditions, findings and measurements are matched to codes where the lexicon knows them (ICD-10-CM, LOINC). A code
  sets the category (`classified_by: code`); otherwise the model's categories stand (`classified_by: model`).
- **Code categories are never removed, and sensitive ones are never lost:** the final set is the code's categories
  plus any sensitive-group category the model proposed (ONTOLOGY rule 3: "gestational diabetes" keeps
  `cond_reproductive` even if a code says only diabetes). Combination codes add their second condition's category.
- Tests named in the sensitive-lab table (drug screens, pregnancy tests, STI tests, lithium levels) take that table's
  category, whatever else applies.
- **Sensitive body sites** (ONTOLOGY rule 6.5): an item at `genitals` or `anus_rectum` without `cond_reproductive` or
  `cond_hiv_sti` → retry → if still neither, both are added.

### 6.5 Titles and notes
- A title or note may not name another health thing: checked against the drugs, conditions and findings named
  elsewhere in the same output and in the person's items. A violation → retry → the offending note is dropped; a
  title is replaced by the item's resolved name.
- Relative time words in titles ("today", "last week") are removed; the date lives in `date_text`.
- A value is never text on a finding or diagnosis: a number with a unit in a title or note → retry as a
  `measurement` mention.

**Private content in titles and notes.** Titles and notes reach every requester who may see the
item, so the decision model checks each one (one call per text, `src/remembrane/notecheck.py`) for a person's name
or relationship, a place, the person's social, work or travel life, and someone else's health. Thresholds were tuned
on 548 titles and notes captured from the development patients (P1–P4) (97% of private notes caught, 3.6% of clean ones flagged; a clinician's role such as
"physio" is not a person). A check of notes for a second health problem, medicine or test was tried and dropped during
the evaluation: it flagged brand and combination names ("part of Biktarvy"), and the retry removed them. A flagged text goes back to
the model in the retry. After the retry, a note or edge note still flagged is dropped (the person's words stay in the
owner-only evidence); a title is kept and logged, because an item can't go without one.

**Sensitive categories, a safety net.** The decision model also reads each new item (title, kind,
notes) for the four sensitive groups. From 0.5 the extractor is asked, in the retry, to check and add the category if
it applies; from 0.8, code adds it if the retry still lacks it (tuned on 202 items: 24 of 27 true flags and none of 32
false ones at 0.8). Adding a category only hides more.

### 6.6 Dates
- `date` is resolved **in code** from `date_text` and the message's `said_on` ("yesterday", "two weeks ago", "since
  Tuesday", "on the 3rd", "last month"). The resolver is deterministic and tested.
- A vague phrase ("years ago", "a while back") gives `unknown`, with the phrase kept.
- No phrase: an `ongoing` mention is dated `said_on`; anything else is `unknown`, bounded by `said_on`.
- A stated length or supply ("for 10 days, started yesterday", "a ten-day supply") gives `expected_end`. The model
  puts every time word of a mention, start and length together, in its one `date_text`.
- **The model's own reading is the fallback.** The model also proposes `date` and `expected_end`. Code uses them only
  when its resolver can't read the phrase, and marks which was used (`date_by`, `end_by`: `code` or `model`).
  Phrases the resolver can't read are logged, so new shapes can be added.

### 6.7 Identity
For each mention the model attached to an existing item, code checks (ONTOLOGY rule 6.6):
- the item exists and was a candidate (or was returned by a request);
- sides don't clash, and body sites are equal or one contains the other, unless `linked_by_person`;
- **recurrence:** a `present` mention of a non-chronic item past its window starts a new item, unless
  `linked_by_person`. `ended` and `absent` mentions join the quiet item.

A failed check makes the mention a new item (with `joined_by: new` and the reason logged). Code identity overrides
the model: the same RxNorm ingredient or LOINC code is always the same item. Existing items are never merged.

### 6.8 Timescale
The model's value, or the kind's default when missing (ONTOLOGY rule 8). Overridden by a code when one decides
(chronic-condition indicator for ICD-10-CM) and by `expected_end`. Allergies and family history are always
`chronic`.

### 6.9 Write
- Each item, with its mentions, is written in its own transaction; edges are written last, and only if both ends
  exist.
- Set by code: `asserted_by: patient` for conversations (`clinician` only for clinical records, §8), `joined_by`,
  `classified_by` per label, and each evidence entry's `said_on`.
- **The excerpt** (the turns the gate kept) is stored verbatim, owner-only, for the person's own search. Turns the
  gate dropped are never stored.

### 6.10 Log
Per conversation: window scores and the gate decision; tokens, cost and latency per stage; every retry; every drop
with its reason. The log serves evaluation, cost reporting and audit.

## 7. The store

| Table | Holds |
|---|---|
| `items` | id, person, kind, title, body_site, side, drug (RxNorm ingredient), timescale, relative, onset_age, created_at |
| `item_codes` | item, system (`rxnorm`, `atc`, `icd10cm`, `loinc`, `snomed`), code |
| `item_categories` | item, category, classified_by |
| `item_labels` | item, label (`body_site`, `drug`), classified_by |
| `mentions` | id, item, state, date, date_by, date_text, ongoing, expected_end, end_by, dose, value, unit, note, asserted_by, reported_source, joined_by, conversation, created_at |
| `edges` | id, from_item, type, to_item, date, asserted_by, reported_source, note, conversation |
| `evidence` | owner (a mention or an edge), source (conversation and message, or clinical record), said_on, quote, question |
| `conversations` | id, source_app, captured_through (last message captured), gate decision, window scores |
| `excerpts` | conversation, turn id, role, said_on, text (owner-only) |
| `capture_log` | per-stage tokens, cost, latency, retries, drops |

Status is never stored: it is derived from mentions at read time (§9). Policies, bindings and the disclosure audit
belong to the read side and are specified there.

## 8. Clinical records (EHR import)

FHIR resources become the same items and mentions, `asserted_by: clinician`:
- **Every coding** of a resource is kept, not just the first; categories come from any coding system.
- MedicationRequest/Statement → a medication item with a `present` mention and its dose; an end date →
  `expected_end`; a stopped or completed status → an `ended` mention.
- Condition → a diagnosis item; `clinicalStatus` resolved or inactive → an `ended` mention.
- Observation → a measurement mention (LOINC, value, unit). AllergyIntolerance → an allergy item.
  FamilyMemberHistory → a family-history item.
- The model adds only what codes don't carry (body site, timescale where no indicator decides) and splits a record
  only when its text holds separate conditions.
- Identity with existing items is the same step as for conversations (§6.7), so a diagnosis the person already
  mentioned gains a clinician mention instead of a duplicate item.
- Clinicians' free-text notes are a later step: their clauses must be split or categorised at write time before
  any requester can see them.
- A record with no end date for a resolved condition or a stopped drug gets an `ended` mention without a date.
- An item whose codes decide no category gets its kind's "other" category (`lab_other`, `cond_other`, `med_other`),
  labelled `unresolved`, so it is never invisible to every requester.
- Importing the same record twice changes nothing: a resource already imported (by its id) is skipped.

**Built** (`src/remembrane/ehr.py`, prompt `prompts/ehr_classify.md`, 2026-11-22). Code side: identity by code
(RxNorm ingredient, LOINC, ICD-10-CM, SNOMED), then by the same kind and title; a combination product is one item per
ingredient. Model side: one call over the import's new diagnoses gives body site, side and timescale, and `same_as`
when a diagnosis is clearly something the person already reported; code checks the closed lists, the side and
body-site guards and rule 6.5, then folds the record into that item (its mentions `joined_by: model`). Splitting a
record that holds separate conditions is not built (no world record needs it). Without a model, a condition's
timescale comes from its status (labelled `unresolved`) and body sites stay empty.

## 9. Derived status (read time)

Computed from an item's mentions, newest first (ONTOLOGY §4, rules 8 and 12):
1. Only `absent` mentions → **absent**.
2. The latest mention is `ended` → **resolved** or **stopped**, unless an earlier `present` mention from a more
   trusted source has not been settled since → **contested**.
3. Otherwise, latest news within the window (or a chronic item, or before `expected_end`) → **active**; past it →
   **status unknown**.
4. A `planned` mention whose date has passed and was never confirmed is shown as "planned, not confirmed".

## 10. Configuration

| Setting | Options |
|---|---|
| Gate | `jev` (hosted, default) · `kev` (self-hosted URL) · `off` (everything goes to extraction) |
| Gate parameters | `W`, `O`, `T`, fixed from the gate set |
| Extractor | an OpenRouter model ID (default `anthropic/claude-haiku-5.5`, reasoning `low`) · an OpenAI-compatible local URL · `claude_cli` (development; it always lets the model think, so its cost and behaviour differ from production) |
| Extractor reasoning | `off` · `low` (default) · `medium` · `high`. On the hard corpus Haiku without reasoning made errors that matter (an absent cough put on the fever; "under control" ended a diabetes); `low` restored quality for about the same cost |
| Budgets | max request rounds (2), max retries (1), max excerpt tokens per call |

## 11. Guarantees and their tests

Each is a test in the suite:
1. Every stored mention and edge has evidence quoted verbatim from the person's own message.
2. An assistant's words are never evidence.
3. Other people's health is never an item, except as `exposure` or `family_history` by role, with no names.
4. No edge exists without the person's (or a clinician's) words for it.
5. Code categories are never removed; sensitive categories proposed by the model are never dropped.
6. Rule 6.5 always holds for sensitive body sites.
7. Dates come from the phrase, never from the model; vague phrases give `unknown`.
8. A failure in one entry never loses another.
9. Capturing the same conversation twice changes nothing.
10. Nothing is deleted: endings and corrections are new mentions.
11. A patient's removing mention never overrides a clinician's `present`; it makes the item `contested`.

## 12. Cost

Tokens and cost are logged per stage. Reported per typical conversation (20 turns, 10 per side) for each tested
model: gate cost, extraction cost, and the share of conversations and of tokens that never reach the LLM.
