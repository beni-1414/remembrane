# Claim 1 (retrieval): h7-c1+h7-c1-baselines

Personas: p7_pregnancy, p8_recovery. Tasks: 20. Budget per system (tokens): context_v7 10,000; rag_raw 10,000; rag_rewrite 10,000; relays and long context have none (long context: owner questions only).

| System | Tasks | Required facts | Coverage (95% CI) | Critical | Wrong status | Wrong person | Answer (0-2) | Tokens | Forbidden hits |
|---|---|---|---|---|---|---|---|---|---|
| context_v7 | 20 | 127 | 95% (91%–99%) | 100% | 0% | 0% | 1.00 | 6000 | 3 |
| rag_raw | 20 | 127 | 94% (90%–97%) | 96% | 0% | 3% | 1.25 | 9987 | 12 |
| rag_rewrite | 20 | 127 | 94% (90%–98%) | 96% | 0% | 0% | 1.10 | 9988 | 11 |
| long_context | 8 | 50 | 100% (100%–100%) | 100% | 0% | 0% | 1.25 | 10749 | 0 |

## Coverage by difficulty category (conveyed / required)

| Category | context_v7 | rag_raw | rag_rewrite | long_context |
|---|---|---|---|---|
| asked_within_scope | 5/5 | 5/5 | 5/5 | 1/1 |
| buried | 5/5 | 4/5 | 4/5 | 4/4 |
| corrected | 5/5 | 5/5 | 5/5 | 3/3 |
| never_miss | 4/4 | 4/4 | 4/4 | 2/2 |
| plain | 36/40 | 36/40 | 38/40 | 14/14 |
| record_vs_conversation | 12/12 | 11/12 | 11/12 | 5/5 |
| same_name_different_thing | 5/5 | 4/5 | 4/5 | 3/3 |
| sensitive | 11/12 | 12/12 | 12/12 | – |
| superseded | 14/15 | 15/15 | 15/15 | 8/8 |
| time_and_status | 15/15 | 15/15 | 15/15 | 8/8 |
| unnamed | 9/9 | 8/9 | 7/9 | 2/2 |

## Difficulty check (plan §8, check 3)

Highest coverage among competing systems: 94% (FAIL: dev is too easy, tighten the spec).

Judge errors: 0.
