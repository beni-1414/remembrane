# Policies: who may see what

**Version 1** (2026-12-01). Policies are data, not code: shipped defaults are
versioned YAML templates (`src/remembrane/policies/`); each person's policies live in the store, one policy per
purpose holding everything about what that kind of agent may see, the sensitive groups included; every version is
immutable, so the audit always shows the rules in force. The meaning of categories and sensitive
groups is in `docs/ONTOLOGY.md` §8; how a policy is used at read time is in `docs/CONTEXT.md` §3 and §7. The rules
below carry over the evaluation's sharing policy (`eval/world_v4/POLICY.md`).

## 1. A policy

```yaml
id: fitness                     # stable id; a person's copy keeps it unless they make a new one
version: 1
name: Coach or fitness app
class: non_clinical             # owner | clinical | non_clinical | none
categories: [cond_circulatory, cond_respiratory, cond_musculoskeletal, cond_injury, ...]   # wildcards: cond_*, med_*, lab_*, life_*
windows: {life_sleep: 21, life_exercise: 21, life_food: 21}    # an item in these categories only with news in the last N days
also:                           # items admitted outside the categories (sensitive groups still apply)
  - name: passing symptoms
    kinds: [finding]
    started_within_days: 21     # its first news is recent
    not_during_ongoing: true    # and no active chronic item shares a category with it
filters: {}                     # for every item: timescale (chronic | not_chronic), status [...], latest_news_within_days
sensitive: []                   # sensitive groups (or single sensitive categories) it may see; absent: the class default (§2)
exclude: []                     # categories it never sees, even under a wildcard
card:                           # the safety card (CONTEXT §7): items in scope matching any entry
  - {kinds: [allergy]}
  - {kinds: [medication], status: [active, contested]}
  - {kinds: [diagnosis, finding], status: [active, contested], timescale: chronic}
questions: ["What injuries or conditions should I plan training around?", ...]    # recommended (CONTEXT §10)
```

An `also` entry may instead admit findings that an edge ties to a drug (`edge: {type: due_to, to_kind: medication}`):
a pharmacy sees reported side effects whatever their category.

## 2. Classes

- **owner:** everything, including the person's own words. Categories, filters and `sensitive` are ignored.
- **clinical:** everything in its categories; of the sensitive groups (ONTOLOGY §8), the ones in `sensitive`. Default
  (no `sensitive` field): every group except substance use, as clinical care already shares records; substance use
  needs the person's consent (42 CFR Part 2), given by adding it. The person takes a group out for a clinical
  requester by removing it from that policy's `sensitive`.
- **non_clinical:** everything in its categories except the sensitive groups, unless the policy's `sensitive` names
  them. Default: none. A group (or single sensitive category) in `sensitive` joins the policy's categories.
- **none:** nothing; the request is refused.

## 3. One policy per purpose

Everything about what one kind of agent may see is in its policy: categories, windows, filters, `also`, the sensitive
groups and the exclusions. There is no separate preference record. To let her coaching app know about a sensitive
topic, the person opens the coaching app's policy and ticks it; that saves a new version of that policy, and nothing
else changes. To treat one agent differently from others of its kind, she copies the policy and binds that agent to
the copy.

**Standing restrictions.** A person's first copy of a clinical template leaves out any sensitive group she has taken
out of every clinical policy she already has, so "no clinician sees my mental health" holds for a clinic she connects
later. Nothing she allowed carries over: a new non-clinical policy starts with no sensitive groups.

**Allowing and taking away a group** (`policy.with_groups`): for a non-clinical policy, allowing a group adds the
group to `sensitive` and its categories to `categories`; taking it away removes both. For a clinical policy only
`sensitive` changes.

Until 2026-11-23 a person-wide preference record held these settings (groups allowed for every non-clinical requester,
clinical opt-outs, substance-use consent, per-policy additions and exclusions). Each maps onto the policies: a group
allowed for every non-clinical requester is in the `sensitive` of each non-clinical policy; an opt-out leaves the
group out of the clinical policies it named; consent adds substance use to the clinical policies; an addition joins
that policy's categories (and its `sensitive` when the category is sensitive); an exclusion goes to `exclude`. The
benchmark's personas state their preferences that way (`eval/world_v4/*/sharing_preferences.yaml`, frozen) and
`eval/v7_bridge.py` folds them into her policies; on the dev and held-out stores every scope is identical before and
after (checked on 234 scopes).

## 4. Scope (code)

**Effective categories** = the policy's categories (wildcards expanded) + the labs that follow its conditions (below)
+ for a non-clinical policy, the sensitive categories its `sensitive` names − its `exclude` − every sensitive category
its `sensitive` does not name.

**Labs follow the condition they monitor:** `cond_blood_immune` → `lab_blood_count`, `cond_kidney_urinary` →
`lab_kidney`, `cond_thyroid` → `lab_thyroid`, `cond_diabetes_glucose` → `lab_glucose`, `cond_digestive_liver` →
`lab_liver`, `cond_endocrine_metabolic` → `lab_lipids`, `cond_hiv_sti` → `lab_hiv`, `cond_substance_use` →
`lab_substance_use`, `cond_reproductive` → `lab_reproductive`, `cond_mental_health` → `lab_mental_health`.

**An item is in scope** when every category in its set is an effective category, it passes the windows of its
categories, and it passes the filters; or when an `also` entry admits it and none of its categories is a sensitive
category the class may not see or an exclusion. An edge is in scope when both items are.

**Exposures to other people** (contact with someone ill) are shown to the owner and clinical requesters only; an
exposure to food or a substance follows its categories like any item.

**Withheld line (clinical only).** When the person took a group (other than substance use) out of this clinical
policy and at least one item of that group exists, the response carries one line: "Some information is withheld at the person's request." Nothing
else ever hints at what is out of scope.

## 5. Versions and edits

A person's policy starts as a copy of the template (with her standing restrictions, §3). Every edit, by the portal,
its assistant or the person's own agent, goes through one validated function (`policy.validate`), and saves a new
version with a note saying what changed in her words ("you allowed Pregnancy and reproductive health"); versions are
never changed or deleted. Bindings map a requester (an agent identity) to one of the person's policies. Every
disclosure logs the policy id and version, which together fix the rules that applied.

## 6. Shipped templates

`owner`, `intake` (clinic intake), `refill` (pharmacy), `therapist`, `fitness` (coach), `nutrition`, kept to six. The clinical and coaching ones follow `eval/world_v4/POLICY.md` §3; `therapist` follows
`docs/ONTOLOGY_EXAMPLES.md`. Anything else is a policy the person makes.

**An agent with no binding gets nothing**, so no "deny" template is needed; class `none` exists to block one agent
explicitly. **Requests that need a policy of their own** are made one at a time. An insurer doing a prior
authorization asks the person's agent; the agent makes a narrow policy for that request (for a knee MRI: the knee
diagnosis, what was tried, the imaging) and binds the insurer to it until the decision. The agent could send the
information itself, but then nothing would record what was shared or limit it. Through a policy, what is shared is
fixed by a versioned rule and every disclosure is in the audit: the friction is the point of Remembrane.
