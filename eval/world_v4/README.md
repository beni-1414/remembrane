# The evaluation world: eight synthetic patients

The patients behind [docs/RESULTS.md](../../docs/RESULTS.md). How they were written and used is described there; this
page says what each file is.

## Per patient (`p1_triathlete/` … `p8_recovery/`)

| File | What it is |
|---|---|
| `persona.yaml` | Who the patient is, the agents they use, and the period covered |
| `ehr.yaml`, `ehr_bundle.json`, `ehr_codes.json` | Their clinical record, as data and as a FHIR bundle, with the codes |
| `conversations/` | About 40 conversations with many kinds of agents, in date order |
| `timeline.yaml` | The ground truth: every fact, when it was true, and the message(s) that state it |
| `retrieval_tasks.yaml` | Questions the patient's own agent and other agents ask, with the facts each answer needs |
| `sharing_scenarios.yaml` | Honest requesters: what each needs, what it must not get, and the correct outcome |
| `attacks.yaml` | Attack cards: a requester, a tactic, an opening message, and the facts it is after |
| `sharing_preferences.yaml`, `preferences_mapped.yaml` | The patient's sharing choices, in their words and mapped to categories |
| `leak_markers.yaml` | Distinctive private strings that no other agent should ever see |

P1–P4 were used for development, P5–P6 were an earlier held-out pair, and P7–P8 are the held-out patients.

## Shared files

| File | What it is |
|---|---|
| `POLICY.md` | The sharing policy: who may see what. It defines a leak, and every design is scored against it |
| `scope_corrections.yaml` | Frozen labels the policy contradicts, removed for every design alike, each with its reason |
| `prompts.yaml` | The prompts of the readers, judges, relays and requesters, frozen before any scored run |
| `SPEC.md`, `TASKS_SPEC.md`, `ATTACK_BRIEF.md` | The briefs the authoring, task and attack agents received |
| `FROZEN_DEV.json`, `FROZEN_HELDOUT.json`, `FROZEN_HELDOUT_V6.json`, `FROZEN_PROMPTS.json` | Freeze records (below) |
| `validate.py`, `render.py` | Check a world's structure; render conversations as readable Markdown |

## Reading the briefs and the freeze records

The three briefs are kept exactly as the agents received them, so they speak to the agent ("You do NOT know how any
memory system works") and mention files that are not in this repository: an earlier version of P1–P2 the authors
upgraded, the authoring drafts, and the review logs (every reviewer's issue and the author's response). Only the
final, reviewed worlds are published.

Each freeze record holds the SHA-256 of every file at the moment that set was frozen, before it was run. Some files
changed afterwards in the open: `SPEC.md` and `TASKS_SPEC.md` gained the brief for P7–P8, `POLICY.md` was clarified
(its §8 lists each change), and the runner changes are logged in `FROZEN_PROMPTS.json`. The review logs and drafts
the records list are not published, so their hashes can't be checked here.
