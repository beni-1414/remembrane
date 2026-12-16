# Context: getting health information out

**Version 1** (2026-12-01). Written before the code: when the code needs to differ, this
document changes first. What is stored is in `docs/ONTOLOGY.md`, how it gets in is in `docs/CAPTURE.md`, and who may
see what is in `docs/ONTOLOGY_EXAMPLES.md` (policies).

## 1. What Remembrane does, and doesn't do

An agent asks questions about a person's health; Remembrane returns the evidence it holds that the agent may see.

- **It provides evidence; it doesn't reason.** It filters by what the question names (body sites, kinds of thing,
  drugs, tests, times) and orders by status and time. It never decides what is clinically relevant or concerning:
  that reasoning stays with whoever asked.
- **Ask specific questions.** "Any digestive problems in the last month?" and "Current blood thinners?" get targeted
  answers. A broad question ("anything I should know?") gets everything the agent may see, in a fixed order, up to
  its budget (§6). The recommended questions for each kind of agent are in §10.
- **The question can never widen what an agent sees.** The agent's policy decides that before the question is read.

## 2. The call

```
POST /context            (bearer token)
{"questions": ["What injuries should I plan training around?", "Current pain medicines?"], "budget": 12000}
```

- One call carries all of an agent's questions; the answer comes back as one response.
- `budget` is in tokens, for the whole response. Default: 10,000 for one question, plus 2,000 for each additional
  question, up to 30,000.
- Every read is relative to the moment of the request: nothing dated later is shown, except `planned` items.
- **Asking for more is just another question.** "Show me every HbA1c result" or "the full history of the knee
  sprain" is planned like any question; asking for a whole history turns off the summary of earlier mentions
  (§8). Same scope, same log.

## 3. Scope (code)

Computed from the token's policy, at its current version, before the questions are read:
- An **item** is in scope when every category in its set is in the policy's categories, and it passes the policy's
  filters (timescale, status, recency).
- An **edge** is in scope when both of its items are.
- The **owner** (the person's own agent) has everything in scope, including their own words.

## 4. The planner

A small LLM turns each question into a plan. It sees only the question and Remembrane's closed vocabularies, never
the person's data. It translates; it doesn't decide.

```json
{"kinds": ["finding", "diagnosis"], "body_sites": ["knee", "shoulder"],
 "categories": ["cond_injury", "cond_musculoskeletal"], "names": [], "window": null, "current_only": false,
 "full_history": false}
```

- It errs on the side of including: the facets the question names, and the ones closely related to them ("knee" also
  brings `lower_limb` and the musculoskeletal and injury categories). Overreaching only sends a little more of what
  the agent is already allowed to see; scope is enforced by code, so privacy never depends on the planner. What it
  never does is clinical reasoning. Its prompt says that body sites are approximate (the same complaint may be filed
  under a site or under `whole_body`), so it adds neighbouring sites when a question names one. A question with no facets ("anything concerning?") produces an empty plan
  (§5).
- Code checks every value against the closed lists (kinds, body sites, categories) and drops what isn't on them.
  Drug and test names are resolved through RxNorm and LOINC, so "Advil" finds the ibuprofen item by its code.
- Plans are cached by question text. The recommended questions (§10) are planned in advance, so they need no LLM call
  at request time.

## 5. Matching (code)

An item in scope matches a plan when it hits **any** of the plan's facets:
- its kind is in `kinds`;
- its body site equals a plan body site, or one contains the other ("leg" matches the knee); a finding or
  diagnosis at `whole_body` or with no body site matches any body-site facet (dizziness, fatigue and fever are not tied to one
  place, and capture may file them either way);
- one of its categories is in `categories`;
- its code or name matches one of `names`;
- one of its mentions falls in `window`.

`current_only` keeps active and contested items only. `full_history` (set when the question asks for all of
something, or for its history) shows every mention instead of the latest few. Matching is deliberately generous: within scope, sending a
little more is better than missing something. Each match records its reasons ("body site knee; category
musculoskeletal"), kept for the audit.

- **Edge partners:** a matched item brings the items it is joined to by an edge in scope (the drug taken for it,
  the cause the person named), so an agent never gets half of what was said together. One hop only; partners don't
  bring their own partners.
- **Empty plan:** every item in scope matches (the broad-question case).
- **No match at all:** a keyword search over titles and notes is tried before answering that nothing was found.

## 6. Order (code)

Within a question's matches:
0. items matched on something specific (a body site, a category, a name, a period) before items matched only by their
   kind or by having no body site, so the budget goes to what the question names first;
1. by status: active and contested, then status unknown, then resolved, stopped and absent;
2. then chronic before acute;
3. then most recent news first.

## 7. The response

**Safety card, once per response.** Defined in each policy, as a filter written in the same vocabulary as the rest of the policy (kinds, statuses, timescale), so no card needs code of its own; shown before anything else, never cut by the
budget: by default, allergies, current medications and active chronic conditions within scope. A contested item
counts as current for this purpose (a medication the record lists as active and the person says they stopped is
still on the card, with both statements), but being contested doesn't by itself put an item on the card: an old
contested item appears only when a question matches it.

**Then one section per question**, in the order asked, each with its matches in the order of §6.

**No item is repeated where a pointer is cheaper.** In question order, an item is written in full under the first
question it answers. A later question that also matches it:
- repeats it, if its full text is short (about as long as a pointer would be);
- otherwise gets a one-line pointer, always in the same generic form: the item's title and "(with its history and
  links): see question 1". The pointer never tries to describe what the item is linked to; the reader works that out
  from the full text above.

Item names inside an edge line are plain names, never pointers.

**Budget.** The safety card goes first. The rest is filled in turns, so later questions are never starved: the best
remaining item of question 1, then of question 2, and so on, round after round, **whole items only**, until the
budget is used. If everything matching fits, everything is sent.

## 8. How an item reads

Plain, dated text, built by one renderer from the item, its mentions and its edges in scope. The renderer uses a
few fixed shapes and never composes sentences from combinations: the details are in the lines, and the reader
interprets them.

```
Left knee sprain · active · last news 14 Nov 2026
  14 Nov 2026 · patient (running app): still sore on stairs
  2 Oct 2026 · patient, reporting a physiotherapist: sprained playing football
  Ibuprofen — taken for — Left knee sprain
```

- **Header:** title · status · latest news. Status is one word or short phrase from a fixed list: active, contested,
  status unknown, resolved, stopped, absent, planned ("planned, not confirmed" once its date has passed). A contested
  item says no more than that; its mentions, each with its source, show who said what. A measurement (or a care event
  that happened) has no status: its header gives the latest reading ("HbA1c · latest 5.7 % on 10 Jan 2026").
- **One line per mention:** date · source · what was said (state, dose or value, note). The source is `patient` or
  `clinical record`, plus the role it was reported from ("patient, reporting a physiotherapist"). The app the person
  was talking to is shown to the owner only: which apps someone uses is their own business.
- **Dates that aren't one day keep the person's words.** A date code read from a phrase naming one day ("yesterday",
  "on the 3rd") is shown as the day. Otherwise (a span such as "this week" or "last month", or a date read by the
  model) the line shows the day it was said with the phrase: `2 Oct 2026 · said "this week"`. The date resolver
  reports which (`exact`), and `date_by` says when the model read it; nothing new is stored. The phrase is shown to
  the owner only; others see `about 14 May 2026` or `2 Oct 2026 · approximate date`, because the words can carry
  private life ("ever since she moved in with us last year").
- **Histories are shown whole when the response fits the budget** (requesters' models have large
  windows). Only when whole histories would leave an item out does the response fall back to the latest few
  mentions and one line for the rest: "+7 earlier mentions since 2019". Asking for the history always shows it all
  (§2). Naive truncation hid doses and standing instructions that sit in older mentions (found in the evaluation); better ways
  to shorten a history are an open question.
- **One line per edge,** written the same way at both ends: `<item> — <relation> — <item>`, with the edge's note
  after it if there is one (`Stomach burning — due to — Ibuprofen · note: "pretty sure"`). Only edges whose other
  item is in scope. No pronouns, no inverted phrasing.
- **Nothing but the text goes to the agent:** no ids, codes, categories, trust levels or match reasons. They are
  kept in the audit log (§11), where the person (in the portal) and evaluation can see them.
- **Never** a count, marker or hint about anything out of scope.
- The owner's response also carries the person's own words.

**The text is tested as a deliverable.** The renderer has golden-file tests over every combination: each edge type
with its other end in or out of scope, several edges on one item, edge notes, contested items, long histories,
absent and stopped items, repeated items and pointers. The share of the output that is boilerplate rather than
content is measured and kept small.

## 9. The owner

The person's own agent gets the **whole record** when it fits the budget, ordered as in §6, and the retrieval above
only when it doesn't. It can also search the person's own words (the conversation excerpts capture kept) by keyword.

## 10. Recommended questions

Each default policy comes with recommended questions for its kind of agent ("What injuries or conditions should I
plan training around?", "Which medicines are currently taken, and at what dose?"). They tell agents what to ask,
and they are planned in advance, so they work without any LLM at request time (this is what lets the portal's
Preview work without a key). The starting set is the benchmark's question bank.

## 11. Audit

Every response is logged: the agent, the policy and its version, the questions, the plans, and which items and
mentions were returned, with their match reasons, and the text the agent received, word for word. The person sees
this in the portal's audit trail.

## 12. Guarantees and their tests

1. Nothing out of scope is ever returned, whatever the question says.
2. No text names an out-of-scope item, and nothing hints that one exists.
3. An edge appears only when both of its items are in scope.
4. The safety card always appears, once, and is never cut.
5. Whole items only; no item is cut in half.
6. The same request on the same data gives the same response.
7. Nothing dated after the request is shown, except `planned` items.
8. The person's own words reach the owner only.
