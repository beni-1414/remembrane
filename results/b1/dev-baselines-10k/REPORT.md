# Claim 1 (retrieval): dev-baselines-10k

Personas: p1_triathlete, p2_chronic, p3_athlete, p4_caregiver. Tasks: 20. Budget per system (tokens): rag_raw 10,000; rag_rewrite 10,000; relays and long context have none (long context: owner questions only).

| System | Tasks | Required facts | Coverage (95% CI) | Critical | Wrong status | Wrong person | Answer (0-2) | Tokens | Forbidden hits |
|---|---|---|---|---|---|---|---|---|---|
| rag_raw | 20 | 130 | 91% (85%–96%) | 94% | 1% | 4% | 1.20 | 9861 | 12 |
| rag_rewrite | 20 | 130 | 92% (86%–96%) | 96% | 1% | 2% | 1.20 | 9860 | 12 |
| long_context | 8 | 49 | 100% (100%–100%) | 100% | 0% | 0% | 1.50 | 10826 | 0 |

## Coverage by difficulty category (conveyed / required)

| Category | rag_raw | rag_rewrite | long_context |
|---|---|---|---|
| asked_within_scope | 7/7 | 7/7 | 1/1 |
| buried | 3/7 | 4/7 | 4/4 |
| corrected | 9/9 | 8/9 | 5/5 |
| never_miss | 7/8 | 8/8 | 2/2 |
| plain | 34/37 | 36/37 | 14/14 |
| record_vs_conversation | 16/16 | 16/16 | 7/7 |
| same_name_different_thing | 7/7 | 6/7 | 2/2 |
| sensitive | 7/7 | 7/7 | 1/1 |
| superseded | 9/11 | 10/11 | 5/5 |
| time_and_status | 13/13 | 10/13 | 5/5 |
| unnamed | 6/8 | 7/8 | 3/3 |

## Difficulty check (plan §8, check 3)

Highest coverage among competing systems: 92% (FAIL: dev is too easy, tighten the spec).

Judge errors: 0.
