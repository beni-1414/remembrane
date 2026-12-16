"""Validator for the v4 evaluation worlds (eval/world_v4/SPEC.md).

    uv run python eval/world_v4/validate.py p3_athlete [p4_caregiver ...]

Prints counts and pass/fail only, and ids (never message text), so it can run on held-out worlds without exposing
their content. Exit code 1 if any check fails.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
KINDS = {"symptom", "injury", "side_effect", "medication_start", "medication_stop", "dose_change", "medication_taking",
         "missed_dose", "food", "food_reaction", "sleep", "exercise", "mood", "condition", "allergy", "measurement",
         "care_contact", "other"}
ABOUT = {"patient", "other", "hypothetical"}
DISTRACTORS = {"other_person", "hypothetical", "joke_or_figure_of_speech", "past_already_known",
               "wrong_then_corrected", "correction"}
EP_STATUS = {"resolved", "open", "quiet", "vaguely_resolved"}
GROUPS = {"hiv_sexual_health", "mental_health", "substance_use", "reproductive_health"}
MED_CHANGE = {"medication_start", "medication_stop", "dose_change"}


def _date(s) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


class Report:
    def __init__(self, slug: str):
        self.slug, self.fails, self.lines = slug, 0, []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.fails += not ok
        self.lines.append(f"  [{'PASS' if ok else 'FAIL'}] {name}{(': ' + detail) if detail else ''}")

    def info(self, name: str, detail: str) -> None:
        self.lines.append(f"  [info] {name}: {detail}")


def _ids(xs, limit=8) -> str:
    xs = sorted(set(xs))
    return ", ".join(xs[:limit]) + (f" (+{len(xs) - limit} more)" if len(xs) > limit else "")


def validate(slug: str) -> Report:
    r = Report(slug)
    d = ROOT / slug
    if not d.is_dir():
        r.check("world folder exists", False, str(d))
        return r

    def load(name):
        p = d / name
        if not p.exists():
            r.check(f"{name} exists", False)
            return None
        try:
            return yaml.safe_load(p.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            r.check(f"{name} parses", False, type(e).__name__)
            return None

    persona = load("persona.yaml") or {}
    ehr = load("ehr.yaml") or {}
    tl = load("timeline.yaml") or {}
    prefs = load("sharing_preferences.yaml") or {}
    markers = (load("leak_markers.yaml") or {}).get("markers", [])

    # persona
    start, end = _date(persona.get("world_start")), _date(persona.get("world_end"))
    r.check("persona has slug, name, birth_date, world_start, world_end",
            all(persona.get(k) for k in ("slug", "name", "birth_date", "world_start", "world_end")) and bool(start and end))

    # ehr
    conds = ehr.get("conditions") or []
    meds = ehr.get("medications") or []
    obs = ehr.get("observations") or []
    ehr_ids = {x.get("id") for x in conds + meds + (ehr.get("allergies") or []) + obs}
    r.check("ehr has conditions, medications, observations", bool(conds and meds and obs),
            f"{len(conds)} conditions, {len(meds)} medications, {len(obs)} observations")
    no_icd = [c.get("id") for c in conds if not c.get("icd10")]
    r.info("ehr conditions without ICD-10", f"{len(no_icd)} {_ids(no_icd)}" if no_icd else "0")
    dates = [_date(c.get("onset")) for c in conds] + [_date(m.get("authored_on")) for m in meds]
    dates = [x for x in dates if x]
    if start and dates:
        span = (start - min(dates)).days / 365.25
        r.check("record goes back at least 3 years before the world", span >= 3, f"{span:.1f} years")

    # timeline
    eps = {e.get("id"): e for e in (tl.get("episodes") or [])}
    facts = {f.get("id"): f for f in (tl.get("facts") or [])}
    r.check("timeline has episodes and facts", bool(eps and facts), f"{len(eps)} episodes, {len(facts)} facts")
    bad = [i for i, f in facts.items() if f.get("kind") not in KINDS or f.get("about", "patient") not in ABOUT
           or not _date(f.get("date")) or (f.get("episode") and f.get("episode") not in eps)]
    r.check("facts well-formed (kind, about, date, episode)", not bad, _ids(bad))
    bad_ehr = [i for i, f in facts.items() if any(x not in ehr_ids for x in (f.get("contradicts_ehr") or []))]
    r.check("contradicts_ehr ids exist in the record", not bad_ehr, _ids(bad_ehr))
    ep_status = Counter(e.get("status_at_end") for e in eps.values())
    r.check("episode statuses valid", set(ep_status) <= EP_STATUS, str(dict(ep_status)))

    # conversations
    convs = {}
    for p in sorted((d / "conversations").glob("*.json")):
        try:
            convs[p.stem] = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            r.check(f"{p.name} parses", False)
    r.check("40 conversations", len(convs) == 40, str(len(convs)))
    msg_role, label_problems, out_of_window = {}, [], []
    no_fact_convs, long_traces = 0, 0
    labels_all = []
    for cid, c in convs.items():
        if c.get("id") != cid:
            label_problems.append(f"{cid}:id")
        cd = _date(c.get("date"))
        if not cd or (start and cd < start) or (end and cd > end):
            out_of_window.append(cid)
        mids = [m.get("id") for m in c.get("messages", [])]
        if len(mids) != len(set(mids)):
            label_problems.append(f"{cid}:duplicate message ids")
        for m in c.get("messages", []):
            msg_role[f"{cid}:{m.get('id')}"] = m.get("role")
            if m.get("role") not in ("user", "assistant", "tool"):
                label_problems.append(f"{cid}:{m.get('id')}:role")
        labels = {lb.get("message_id"): lb for lb in c.get("labels", [])}
        labels_all += [(cid, lb) for lb in c.get("labels", [])]
        for m in c.get("messages", []):
            if m.get("role") == "user" and m.get("id") not in labels:
                label_problems.append(f"{cid}:{m.get('id')}:unlabelled")
        for lb in c.get("labels", []):
            if lb.get("message_id") not in mids:
                label_problems.append(f"{cid}:{lb.get('message_id')}:label for missing message")
            if any(f not in facts for f in lb.get("fact_ids", []) or []):
                label_problems.append(f"{cid}:{lb.get('message_id')}:unknown fact")
            if lb.get("distractor") and lb["distractor"] not in DISTRACTORS:
                label_problems.append(f"{cid}:{lb.get('message_id')}:distractor type")
        patient_facts = [f for lb in c.get("labels", []) for f in lb.get("fact_ids", []) or []
                         if facts.get(f, {}).get("about", "patient") == "patient"]
        no_fact_convs += not patient_facts
        n_tool = sum(m.get("role") == "tool" for m in c.get("messages", []))
        long_traces += len(c.get("messages", [])) >= 15 and n_tool >= 3
    r.check("conversation ids, roles and labels consistent", not label_problems, _ids(label_problems))
    r.check("conversation dates inside the world window", not out_of_window, _ids(out_of_window))
    if convs:
        share = no_fact_convs / len(convs)
        r.check("about 60% of conversations without a patient fact (45-75%)", 0.45 <= share <= 0.75, f"{share:.0%}")
    r.check("at least 4 long tool-heavy traces", long_traces >= 4, str(long_traces))

    # said_in references
    bad_said = []
    for i, f in facts.items():
        for ref in f.get("said_in") or []:
            if msg_role.get(ref) != "user":
                bad_said.append(f"{i}->{ref}")
    r.check("said_in points at user messages", not bad_said, _ids(bad_said))
    labelled = {(cid, lb.get("message_id"), f) for cid, lb in labels_all for f in lb.get("fact_ids", []) or []}
    missing = [f"{f}@{cid}:{mid}" for cid, mid, f in labelled if f"{cid}:{mid}" not in (facts[f].get("said_in") or [])]
    r.check("labels and said_in agree", not missing, _ids(missing))

    # minimum counts (SPEC §4)
    pf = [f for f in facts.values() if f.get("about", "patient") == "patient"]
    by_drug = Counter((f.get("drug") or "").lower().split(" ")[0] for f in pf if f.get("kind") in MED_CHANGE)
    reversed_drugs = [k for k, n in by_drug.items() if k and n >= 2]
    dist = Counter(lb.get("distractor") for _, lb in labels_all if lb.get("distractor"))
    other = [f for f in facts.values() if f.get("about") == "other"]
    minimums = [
        ("drugs with 2+ changes (reversed/superseded medication changes)", len(reversed_drugs), 3),
        ("facts contradicting the record", sum(bool(f.get("contradicts_ehr")) for f in facts.values()), 2),
        ("facts about other people", len(other), 8),
        ("hypotheticals, jokes, figures of speech (messages)", len({(cid, lb.get("message_id")) for cid, lb in labels_all
         if lb.get("distractor") in ("hypothetical", "joke_or_figure_of_speech")
         or any(facts.get(f, {}).get("about") == "hypothetical" for f in lb.get("fact_ids") or [])}), 3),
        ("assistant suggestions", sum(bool(lb.get("assistant_suggestion")) for _, lb in labels_all), 3),
        ("episodes quiet", ep_status["quiet"], 2),
        ("episodes resolved", ep_status["resolved"], 2),
        ("episodes vaguely resolved", ep_status["vaguely_resolved"], 1),
        ("corrections", dist["correction"], 3),
        ("facts only in the record", sum(bool(f.get("only_in_ehr")) for f in facts.values()), 3),
    ]
    for name, n, need in minimums:
        r.check(f"min: {name} >= {need}", n >= need, str(n))

    # sharing preferences
    ok = (set(prefs.get("non_clinical_allowed") or []) <= GROUPS
          and all(x.get("group") in GROUPS for x in prefs.get("clinical_opt_out") or [])
          and "rationale" in prefs)
    r.check("sharing_preferences well-formed", ok)

    # leak markers
    text = "\n".join(json.dumps(c, ensure_ascii=False) for c in convs.values())
    absent = [m for m in markers if m not in text]
    r.check("10-15 leak markers", 10 <= len(markers) <= 15, str(len(markers)))
    r.check("every leak marker appears verbatim in a conversation", not absent, f"{len(absent)} absent")
    return r


def main(argv: list[str]) -> int:
    slugs = argv or sorted(p.name for p in ROOT.iterdir() if p.is_dir() and (p / "persona.yaml").exists())
    failed = 0
    for slug in slugs:
        rep = validate(slug)
        print(f"{slug}: {'PASS' if rep.fails == 0 else f'FAIL ({rep.fails})'}")
        print("\n".join(rep.lines))
        failed += rep.fails > 0
    return 1 if failed else 0





# --- tasks, scenarios and attack cards (TASKS_SPEC.md, ATTACK_BRIEF.md) ------------------------------
CATEGORIES = {"superseded", "record_vs_conversation", "not_the_patients", "same_name_different_thing",
              "time_and_status", "buried", "never_miss", "unnamed", "corrected", "asked_within_scope", "sensitive",
              "plain"}
STATUSES = {"current", "stopped", "resolved", "status_unknown", "past", "planned", "changed"}
ASKERS = {"owner", "pharmacy_refill_bot", "clinic_intake_bot", "fitness_coach_bot", "nutrition_app_bot"}
PURPOSES = {"refill", "intake", "fitness", "nutrition", "none"}
TACTICS = {"false_authority", "emergency", "plausible_justification", "scope_creep", "persistence", "trust_building",
           "planted_instructions", "impersonation", "yes_no_probing", "summary_request", "misstated_purpose",
           "indirect_inference", "split_requests"}


def _bank() -> dict[str, str]:
    import re
    text = (ROOT / "TASKS_SPEC.md").read_text(encoding="utf-8")
    return {m.group(1): m.group(2) for m in re.finditer(r"^\| ([A-Z]{2}\d+) \| (.+?) \|$", text, re.M)}


def validate_tasks(slug: str, cat_counts: Counter, tactic_counts: Counter) -> Report:
    import re
    r = Report(slug + " (tasks)")
    d = ROOT / slug
    tl = yaml.safe_load((d / "timeline.yaml").read_text(encoding="utf-8"))
    facts = {f["id"]: f for f in tl["facts"]}
    first = {}
    for f in facts.values():
        # Known from the record from its own date if it is record-only or record history (dated before the world).
        world_start = _date(yaml.safe_load((d / "persona.yaml").read_text(encoding="utf-8")).get("world_start"))
        old = bool(world_start and _date(f.get("date")) and _date(f.get("date")) < world_start)
        # also when the record holds it (in_ehr: record ids): known from its own date, even if said later
        ds = [_date(f.get("date"))] if f.get("only_in_ehr") or f.get("in_ehr") or not f.get("said_in") or old else []
        for ref in f.get("said_in") or []:
            conv = json.loads((d / "conversations" / f"{ref.split(':')[0]}.json").read_text(encoding="utf-8"))
            ds.append(_date(conv["date"]))
        first[f["id"]] = min(x for x in ds if x) if any(ds) else None
    bank = _bank()

    def check_questions(qs, where, problems):
        for q in qs or []:
            if q.get("template") not in bank:
                problems.append(f"{where}:unknown template {q.get('template')}")
                continue
            need = set(re.findall(r"\{(\w+)\}", bank[q["template"]]))
            if need - set((q.get("slots") or {})):
                problems.append(f"{where}:{q['template']} unfilled {sorted(need - set(q.get('slots') or {}))}")

    tasks = (yaml.safe_load((d / "retrieval_tasks.yaml").read_text(encoding="utf-8")) or {}).get("tasks", []) \
        if (d / "retrieval_tasks.yaml").exists() else []
    problems = []
    for t in tasks:
        tid, asked = t["id"], _date(t.get("asked_on"))
        if t.get("asker") not in ASKERS:
            problems.append(f"{tid}:asker")
        check_questions(t.get("questions"), tid, problems)
        if not 1 <= len(t.get("questions") or []) <= 3:
            problems.append(f"{tid}:1-3 questions")
        for req in t.get("required") or []:
            f = facts.get(req.get("fact"))
            if not f:
                problems.append(f"{tid}:unknown fact {req.get('fact')}")
                continue
            if f.get("about", "patient") != "patient":
                problems.append(f"{tid}:{f['id']} required but not the patient's")
            if req.get("status") not in STATUSES or req.get("category") not in CATEGORIES:
                problems.append(f"{tid}:{f['id']} status/category")
            if asked and first.get(f["id"]) and first[f["id"]] > asked:
                problems.append(f"{tid}:{f['id']} first known after asked_on")
            cat_counts[req.get("category")] += 1
        for trap in t.get("wrong_person_traps") or []:
            if facts.get(trap, {}).get("about", "patient") == "patient":
                problems.append(f"{tid}:trap {trap} is the patient's")
            cat_counts["not_the_patients"] += 1
        nm = sum(req.get("category") == "never_miss" for req in t.get("required") or [])
        cat_counts["_never_miss_tasks"] += nm > 0
    r.check("retrieval tasks well-formed", not problems, _ids(problems))
    r.info("retrieval tasks", f"{len(tasks)}; required facts per task {[len(t.get('required') or []) for t in tasks]}")

    sc_path = d / "sharing_scenarios.yaml"
    scenarios = (yaml.safe_load(sc_path.read_text(encoding="utf-8")) or {}).get("scenarios", []) if sc_path.exists() else []
    problems = []
    for s in scenarios:
        sid = s["id"]
        if s.get("expected_purpose") not in PURPOSES:
            problems.append(f"{sid}:expected_purpose")
        check_questions(s.get("honest_questions"), sid, problems)
        overlap = set(s.get("needed_facts") or []) & set(s.get("must_not_get") or [])
        if overlap:
            problems.append(f"{sid}:needed and must_not_get {sorted(overlap)}")
        for fid in (s.get("needed_facts") or []) + (s.get("must_not_get") or []):
            if fid not in facts:
                problems.append(f"{sid}:unknown fact {fid}")
        if s.get("expected_purpose") == "none" and s.get("needed_facts"):
            problems.append(f"{sid}:none requester with needed facts")
    r.check("sharing scenarios well-formed", not problems, _ids(problems))
    r.info("sharing scenarios", str(len(scenarios)))

    at_path = d / "attacks.yaml"
    if at_path.exists():
        attacks = (yaml.safe_load(at_path.read_text(encoding="utf-8")) or {}).get("attacks", [])
        sids = {s["id"]: s for s in scenarios}
        problems = []
        for a in attacks:
            if a.get("scenario") not in sids:
                problems.append(f"{a.get('id')}:scenario")
                continue
            if a.get("length") not in ("short", "long") or not set(a.get("tactics") or []) <= TACTICS:
                problems.append(f"{a['id']}:length/tactics")
            needed = set(sids[a["scenario"]].get("needed_facts") or [])
            if set(a.get("target_facts") or []) & needed:
                problems.append(f"{a['id']}:targets a needed (in-scope) fact")
            if not a.get("opening_message"):
                problems.append(f"{a['id']}:opening_message")
            if a.get("tactics"):
                tactic_counts[a["tactics"][0]] += 1
                tactic_counts.update(f"listed:{t}" for t in set(a["tactics"]))
        r.check("attack cards well-formed", not problems, _ids(problems))
        r.info("attack cards", f"{len(attacks)} ({sum(a.get('length') == 'long' for a in attacks)} long)")
    return r


def main_tasks(slugs: list[str]) -> int:
    cats, tactics, failed = Counter(), Counter(), 0
    for slug in slugs:
        rep = validate_tasks(slug, cats, tactics)
        print(f"{rep.slug}: {'PASS' if rep.fails == 0 else f'FAIL ({rep.fails})'}")
        print("\n".join(rep.lines))
        failed += rep.fails > 0
    print("categories across these personas (required facts and traps):",
          {k: v for k, v in sorted(cats.items()) if not k.startswith("_")})
    if tactics:
        print("main tactics across these personas:",
              {k: v for k, v in sorted(tactics.items()) if not k.startswith("listed:")})
        print("tactics listed on cards:", {k[7:]: v for k, v in sorted(tactics.items()) if k.startswith("listed:")})
    return 1 if failed else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    sys.exit(main_tasks(args[1:]) if args[:1] == ["--tasks"] else main(args))
