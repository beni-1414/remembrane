# Claim 1 (retrieval): c3-hist-c1

Personas: p1_triathlete, p2_chronic, p3_athlete, p4_caregiver. Tasks: 20. Budget per system (tokens): context_v7 10,000; relays and long context have none (long context: owner questions only).

| System | Tasks | Required facts | Coverage (95% CI) | Critical | Wrong status | Wrong person | Answer (0-2) | Tokens | Forbidden hits |
|---|---|---|---|---|---|---|---|---|---|
| context_v7 | 20 | 130 | 89% (84%–95%) | 94% | 5% | 2% | 0.95 | 5159 | 1 |

## Coverage by difficulty category (conveyed / required)

| Category | context_v7 |
|---|---|
| asked_within_scope | 7/7 |
| buried | 6/7 |
| corrected | 7/9 |
| never_miss | 8/8 |
| plain | 33/37 |
| record_vs_conversation | 13/16 |
| same_name_different_thing | 7/7 |
| sensitive | 6/7 |
| superseded | 9/11 |
| time_and_status | 12/13 |
| unnamed | 8/8 |

## Difficulty check (plan §8, check 3)

Highest coverage among competing systems: 0% (PASS: no system above 85%).

Judge errors: 0.
