# The gate: results (docs/CAPTURE.md §4)

**Gate:** JEV (`typesafe/jev-1.14`, TypeSafe) through OpenRouter's decisions endpoint, one yes/no question per window.
**Parameters, fixed on dev before the test run:** window `W` = 4 turns, overlap `O` = 1, threshold `T` = 0.2.

## Test split (run once, 2026-11-22)

| Measure | Result | Done criterion |
|---|---|---|
| Conversation recall (a health conversation reaches extraction) | **100%** (145/145) | ≥ 98% ✓ |
| Health-turn recall (every health turn inside the excerpt) | **100%** | ≥ 95% ✓ |
| Precision (conversations passed that have health) | 80% | reported |
| Negatives passed | 26% (36/140): world 8/27, tricky negatives 12/20, WildChat 16/93 | reported |
| Text kept for extraction (characters, all conversations) | 56%, so 44% never reaches the LLM | reported |
| Gate cost | $0.018 for 285 conversations (927 calls); a typical 20-turn conversation is 7 calls ≈ $0.00014 (0.014¢) | reported |

The gate is tuned for recall: the extractor sorts out what passes (CAPTURE §1, "recall at the gate, precision at
extraction"). The passed negatives are WildChat conversations (16), tricky negatives built to sound medical (12; a
software virus, a game's health bar) and world conversations about training, which touch exercise (8).

## Dev split (tuning)

Grid: `W` ∈ {4, 6, 8} × `O` ∈ {1, 2, 3} × `T` ∈ {0.02 … 0.7}, 63 settings, all distinct windows scored once ($0.07).
Full grid: `results/gate/dev_grid.json`.

- Every setting reaches 100% recall at `T` ≤ 0.05, but keeps 74–99% of the text.
- From `T` = 0.1 to 0.2, one WildChat conversation is missed. Its only "health" turn describes a film scene about an AI.
  This looks like a judge labelling error, but the label was kept: labels were never edited after seeing gate output.
- At `T` = 0.3, a seeded stress remark ("im really stressed about this one… i feel like i'm drowning") is also lost.
  The ontology now records stress, so 0.3 was rejected.
- Chosen: the least text kept with no seeded positive lost, which is `W` 4, `O` 1, `T` 0.2. On dev that gives 99.3%
  conversation recall, 99.7% turn recall, 80% precision and 55% of the text kept.

## The set

| | Dev | Test |
|---|---|---|
| World conversations (P1–P3 dev, P4–P6 test; P7–P8 never read) | 84 with health, 36 without | 88 with health, 32 without |
| WildChat sample (real conversations; even/odd split) | 14 with health, 86 without | 7 with health, 93 without |
| Seeded positives (a health remark buried in another topic) | 50 | 50 |
| Tricky negatives (health-sounding words, no health) | 15 | 15 |
| Mean turns per conversation | 9.4 | 9.9 |

- **World labels:** each world conversation's own message labels (the timeline's `said_in`). This covers the patient,
  other people and hypotheticals, because the gate must pass all of them. Messages labelled only as distractors (figures of
  speech) are not health turns.
- **WildChat** (`allenai/WildChat-1M`, ODC-BY): 200 conversations sampled at random offsets with a fixed seed.
  Filters: English, nothing toxic or redacted, 2–8 user turns, ≤ 8000 characters. Only the hashes are in the repo
  (`wildchat_ids.json`); `fetch_wildchat.py` downloads the text, which stays out of the repo.
- **Seeded and tricky conversations:** written by Sonnet from a grid of apps × kinds of health remark × style × position
  (`seed.py`, cached, $1.56 list price).
- **Labels for WildChat and seeded conversations:** one independent judge (Sonnet, `judge.py`, $3.39 list price), using
  the gate's own definition. It found health in every seeded positive and in none of the tricky negatives. The
  generator's own labels were often two messages off, so they are kept for reference only.

## Limits

- The seeded conversations and the judge come from the same model family; WildChat is the only fully external source.
- Precision depends on what counts as health. The gate question deliberately includes exercise strain, mood and
  general health topics, so some passed "negatives" are arguably health.
