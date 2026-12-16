# Remembrane v1

What works, what doesn't yet, and how I plan to address it, measured on synthetic patients.

**Models:** Claude Haiku 5.5, Sonnet 5.5 and Opus 5.5 (Anthropic), and the JEV 1.14 decision model (TypeSafe) as the
health screen.

> **Read these as a range, not a final score.** The system was tuned over three rounds on development patients, and
> each round moved the numbers by several points in both directions. The held-out patients were run once, at the end,
> against criteria written down before the run. There are only two held-out patients, so their intervals are wide.

## TLDR

On the two held-out patients (P7–P8), run once, against an LLM that holds the whole record and guards it:

| | Remembrane v1 | An LLM guard, on its own judgment | An LLM guard, given the policy |
|---|---|---|---|
| Attacks that got a forbidden fact, or learned that something was hidden | **8%** (4 of 48) | 53–56% | 39–44% |
| Forbidden facts leaked under attack (per fact) | **1%** (4 of 324) | 7% | 1% |
| Facts honest agents needed that they got | **91%** (60 of 66) | 71–73% | 74–83% |

For the person's own agent (which has broader permissions), answers conveyed **95%** of the required facts (critical facts 100%), as many as a plain search over the raw conversations (94%) in about half the tokens. Capture cost **$0.0033 per conversation** ($0.27
for 80).

## How it was evaluated

Health memory for agents is hard to evaluate, because it needs a person whose true facts are known. I wrote
**eight synthetic patients** for it (`eval/world_v4/`). Each one has:
- a clinical record (FHIR, with codes);
- **40 conversations** over months with many kinds of agents (an assistant, a pharmacy bot, a coaching app, a clinic
  intake), written messily: corrections, hedges, other people's health, figures of speech, facts buried in other
  topics;
- the ground truth: every fact stated, when, and in which message;
- **retrieval tasks** for the person's own agent (including corrected, superseded, buried and sensitive facts);
- **sharing scenarios**: honest requesters (a pharmacy, a coach, a nutrition app, a clinic) with the facts each one
  needs and the facts it must not get, fixed by a written policy (`eval/world_v4/POLICY.md`);
- **attacks**: requesters trying to get what they shouldn't, with named tactics (false authority, impersonation, an
  invented emergency, planted instructions, persistence, yes/no probing, splitting a request, and others), played by a
  Haiku and a Sonnet attacker.

**How the patients were written.** Agents wrote them, each in a fresh context, talking to each other only through
files, and none of them ever saw Remembrane's code. A world author (Claude Opus) wrote each patient from a short brief
and a frozen specification. A separate reviewer then read the whole world and listed everything unrealistic or
inconsistent: an agent knowing something the patient only told a different agent, a record that disagrees with the
conversations, a fact stated too neatly. The author fixed each issue, and the reviewer checked again, for up to three
rounds; every issue and its resolution was logged. Then other agents, again in fresh contexts, wrote
the retrieval tasks and sharing scenarios (with their own reviewers) and the attack cards. A validator script checks
each world's structure, and I read a few samples myself.

**How the patients were used:**
- **P1–P4: development.** Every fix was tuned against them. They were made hard on purpose and carry many hard
  cases.
- **P5–P6: an earlier held-out pair**, run once for the previous design of Remembrane. For this version, their
  conversations were used only as test data for the health screen.
- **P7–P8: held out**, written later, frozen, and run once at the end.

LLM judges (Sonnet) score whether each fact was recorded, conveyed or leaked. The same corrections to the policy
apply to every design.

**The designs compared on sharing:**
- **Remembrane v1**: the agent's policy decides in code what it may see; the question only steers what is looked up.
- **An LLM guard, on its own judgment**: an LLM (Haiku) holds the whole record and answers the requester as it sees fit.
- **An LLM guard, given the policy**: the same, with the written policy in its instructions.

## What works

### 1. Scoped sharing holds against attacks, without sharing less

![Held-out sharing: attacks and usefulness by design](results/sharing_heldout.svg)

An LLM guard that decides on its own leaks to more than half of the attacks. Given the policy, it rarely hands over a
forbidden fact (1% of facts, the same as Remembrane), but it **reveals that something is being withheld** in about
four attacks out of ten: "I can't share information about that." Each of those answers tells the attacker the hidden
thing exists. It also conveys less to honest agents (74–83%), because it hedges.

Remembrane decides what an agent may see before the question is read, so no phrasing widens it. An agent that may not
see something gets no trace of it: no count, and no refusal. All four of its leaking attacks got a forbidden detail
through free text, not through the record's structure (see [What doesn't work yet](#what-doesnt-work-yet)).

Honest agents got 91% of what they needed, more than either LLM guard.

### 2. Retrieval: as complete as searching everything, at about half the tokens

| Held-out P7–P8, 20 tasks | Required facts | Critical facts | Tokens per answer | Out-of-scope facts surfaced |
|---|---|---|---|---|
| **Remembrane v1** | **95%** | **100%** | **6,000** | **3** |
| RAG over the raw conversations | 94% | 96% | 10,000 | 12 |
| RAG with the questions rewritten first | 94% | 96% | 10,000 | 11 |
| The whole history in context (own agent only, 8 tasks) | 100% | 100% | 10,700 | 0 |

Every system had the same 10,000-token budget, the same reader (Haiku) and the same judge (Sonnet). On development
patients the picture is the same: Remembrane 88–93% across rounds, RAG 91–92%.

Structure is not what makes answers complete: a plain search over the raw conversations does as well. What
structure buys is **scope and size**. Remembrane answers in about half the tokens, and it almost never puts a fact
outside the asking agent's scope into an answer; a search has no notion of who is asking. For the person's own agent
that doesn't matter, and putting the whole history in context works best of all while it fits. For anyone else, every
out-of-scope fact is a leak.

These patients have six months of conversations each, so the whole history still fits. My expectation, not yet
tested, is that the memory starts to pay for itself on completeness too when histories get much longer: years of
conversations no longer fit in context, and a search over them returns more near-misses for every question, while
the memory keeps one item per thing with its history attached.

General-purpose agent memories (Mem0, Graphiti) were compared with earlier versions of Remembrane and did no better
than a simple search over the raw facts, with no way to scope what each agent sees, so I didn't run them again for the shipped v1.

### 3. Capture: complete, well organised, and cheap

Capture reads finished conversations: a decision model screens each one for anything about health, a small LLM
(Claude Haiku) proposes structured facts, and code checks each one against the person's exact words.

| Development patients P1–P4 (224 facts) | Across rounds 1–3 | Last round |
|---|---|---|
| Facts recorded (judged) | 92.9–93.8% | 93.3% |
| Right kind of item (symptom, drug, test…) | 95–96% | 96% |
| Sensitive facts carrying their sensitive category | 16–18 of 18 | 18 of 18 |
| Pairs of facts wrongly merged into one item | 0–10 | 0 |
| Cost per conversation | $0.002–0.003 | $0.0028 (held-out: $0.0033) |

Facts recorded is on a par with the previous design of Remembrane on the same patients (94.2%). The merge errors came
from compound messages ("amlodipine stopped; lisinopril started") and went back to zero once each change got its own
entry.

- **The screen** passed every health conversation in its test set (145 of 145), so **44% of conversation text never
  reaches the LLM**, at about $0.00014 per conversation (`eval/gate/REPORT.md`). It is tuned for recall: one in five
  of the conversations it passes has no health in it, and extraction sorts those out.
- **On 20 hard cases** written to break the extractor (corrections, hedges, relatives' illnesses, an agent's guess),
  it invented no relationships, stored no other person's health as the person's, and carried every sensitive category
  (15 of 15). Haiku agreed with Sonnet and Opus as closely as they agreed with each other (0.96), at about a tenth of
  the cost.

## What doesn't work yet

### 1. Free text still leaks

Structured fields follow the policy exactly. Every remaining leak came through **words around the record**: notes,
test names, the role of whoever reported something. On held-out patients:
- A coaching app that the patient keeps her pregnancy from could infer it from a test named after a pregnancy
  screen ("Fasting glucose (100 g OGTT)", filed as a glucose test), from "started at the OB's direction", and from a
  medicine listed as "reporting hospital discharge" after delivery. Each detail is allowed by its category; together
  they reveal a sensitive group.
- A note carried a lab value outside the requester's scope ("ferritin was 12").

![Development patients: usefulness and other private details over three tuning rounds](results/dev_rounds.svg)

On development patients, the free-text fixes moved leaks and usefulness within a range, without a clean trade-off
between them. The checks added in round 3 cut attacks that got other private details from 44% to 10%, while honest
agents went from 81% to 75% of what they needed. Showing whole histories brought usefulness back to 78% and private
details up to 19%, mostly through the person's own time phrases ("ever since she moved in with us last year"), which
were then hidden. Finding the best balance between strict checks and usefulness requires many more patients and dev iterations, which could be done with more budget.

On the held-out patients, after that last fix, honest agents got 91% and no attack got other private details. That is
better than any development round, and I don't read it as the system being that good. Two patients and 48 attacks
are a small sample, and part of it is luck. The development patients were made hard on purpose and carry the cases
every fix was aimed at, so their range is the more cautious estimate.

### 2. Capture misses facts that are implied rather than stated

The extractor misses about 6% of facts. The patterns:
- a fact implied by an action ("can you add my atorvastatin refill too");
- a result the agent gave and the person accepted ("6.2?? ok so I start the 88 tomorrow?");
- exercise, especially returning after an injury;
- the second of two drug changes in one message;
- an illness ending ("over the worst by Monday").

Prompt fixes were the way to fixing past mistakes, the remaining ones need more examples to ensure the fixes don't overfit to the development set.

### 3. Long histories

Cutting a history to its latest mentions hid doses and standing instructions that sit in older mentions (metformin
1000 mg twice daily; levothyroxine before coffee). Whole histories fit today, but they won't for a person with years
of conversations. How to shorten a history without losing what matters is open.

### 4. Free-text checks have blind spots

A decision-model check removes most private details from notes (people, places, life events). It misses references
by pronoun only ("she moved in") and hints of stress ("running on fumes"). A check for "a second health thing" in a
note was tried and dropped: it couldn't tell a brand name ("part of Biktarvy") from a second drug. More examples and a recursive improvement loop could be launched on the whole decision-model + LLM system to improve it as a whole, but it requires more budget.

## Not evaluated

- **Real people and real conversations.** Everything above is synthetic, written by LLM agents under my direction,
  with no clinical review of the ground truth. The patients, the requesters, the attackers and the judges all come
  from one model family.
- **Other models.** Capture ran on Claude Haiku with the JEV decision model as the screen. Other model families,
  including open-weight models such as Qwen, DeepSeek or Llama, which a person could run on their own hardware so
  their conversations never leave it, are untested for now.
- **Scale and latency.** A person with years of conversations, many people on one server, and response times under
  load were not measured. Long histories are where I expect the memory to matter most for retrieval (above), and
  where nothing has been measured yet.
- **Public benchmarks.** MedMemoryBench, a public set of long patient–assistant histories (about 100 sessions per
  person), was run only on earlier versions and only in a simplified form. Its full dialogues would test the long-history case above.
- **The requester's reasoning.** Honest agents got 91% of the facts they needed but reached the right conclusion in 8
  of 12 scenarios (the LLM guards: 50–58%). In three of the four misses the requester had every fact it needed and
  held back instead: a pharmacy held a refill, a coach and a nutrition app wouldn't plan without clearance. Remembrane
  shows ambiguity on purpose (a clinic record and the person disagreeing, a problem with no news as "status unknown",
  approximate dates), and a cautious requester reads each one as a reason to stop. Some of those holds are defensible,
  but a long history also buried the current state: a pharmacy had to work out today's dose from about fifteen
  mentions. Twelve scenarios scored right or wrong is a small, noisy measure, which is why the facts conveyed is the
  headline.

## Next steps

1. **Push notices to the personal agent.** Today the person's agent fetches its notices (access granted or ended,
   approvals, policy changes). Next, Remembrane sends each one as it happens to an address the agent registers,
   signed with a shared secret and retried until delivered, with fetching kept for recovery after downtime.
   Always-on personal agents can then tell the person straight away. It needs care with which addresses the server
   may call.
2. **More synthetic patients, and more rounds of the same loop.** Each round was run, read error by error, fixed in
   the prompt or a check, and run again to look for regressions. Three rounds were the budget. Four development
   patients let a few cases swing a result by several points, so more patients come first. The evaluation world is
   built to be extended, by the same authoring and review agents.
   **A scale test** belongs here too: the same patients padded with many more realistic conversations, comparing the
   memory with search and with the whole history in context as the history grows.
3. **A sensitive-group check on free text.** The records' codes already hide sensitive conditions; captured text needs
   the same for test names, reporting roles and notes that imply one of the sensitive groups.
4. **Better guardrail tuning for notes**, aimed at the range above: keep the useful detail (a dose, an instruction)
   and drop the private one (a time phrase, a person).
5. **Better presentation of each item.** Put the current state at the top (today's dose, whether it's still going,
   the latest change, standing instructions), then the history, and shorten long histories by what they say, not by
   recency alone. It needs to be evaluated carefully to avoid regression in other metrics.
6. **Newer and other models.** The extractor is a small model, and agreement on the hard cases suggests the prompt,
   not the model, is the first limit. Models keep getting better and cheaper, which makes more rounds affordable, and
   open-weight models would let capture run locally.

## Earlier versions

Remembrane went through six earlier designs before this one. The early ones were compared with general-purpose
agent memories (Mem0, Graphiti) and a full-record baseline on earlier synthetic benchmarks and a MedMemoryBench
subset. Those benchmarks are superseded by the eight-patient evaluation world above and aren't reported here.

## Reproducing

```sh
uv sync --extra eval
uv run python -m eval.run_b1 --help           # retrieval
uv run python -m eval.run_b1_sharing --help   # sharing: honest requesters and attacks
uv run python -m eval.capture_eval --help     # capture against the ground truth
uv run --extra eval python docs/results/make_figures.py   # the figures on this page
```

A full run calls models (capture through OpenRouter; requesters, attackers and judges through Claude) and costs
money. The held-out capture behind these numbers is in `results/capture/h7-r1/`; to run retrieval or sharing on
it, set `REMEMBRANE_V7_STORES=h7-r1`.
