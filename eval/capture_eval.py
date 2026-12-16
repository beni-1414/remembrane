"""Capture scored against the world's ground truth on dev P1–P4.

Run: per persona, the clinical record is imported (code side + model step), then the 40 conversations are captured in
date order through the real pipeline (cleanup → gate → extraction → code). The store is saved to
results/capture/<run>/<persona>.sqlite.

Score, against the timeline (`facts` with `said_in`, the messages where the patient states each fact):
- fact recall: a patient fact is captured when a patient-asserted mention quotes one of its messages; its kind is
  checked against the ontology's kinds for that fact kind (reported separately);
- false captures: mentions resting only on messages that state other people's health, hypotheticals or figures of
  speech (hard criterion: other people are never items);
- sensitive-category recall: facts whose codes or kind put them in a sensitive group must land on an item carrying a
  category of that group;
- identity, in the new ontology's terms (an item is one thing; a timeline episode can hold several items: the pain,
  the diagnosis, the drug): merges are items holding facts of different episodes (or different drugs); continuity is
  the share of same-episode, same-kind fact pairs (finding/diagnosis) and same-drug pairs that share an item.

    python eval/capture_eval.py run --run-id c2-r1 [--personas p1_triathlete ...]
    python eval/capture_eval.py score --run-id c2-r1
"""

from __future__ import annotations

import argparse
import glob
import itertools
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from remembrane import codes, ehr, rxnorm, vocab  # noqa: E402
from remembrane.gate import Gate  # noqa: E402
from remembrane.ingest import capture  # noqa: E402
from remembrane.llm import LLM  # noqa: E402
from remembrane.store import Store  # noqa: E402

DEV = ("p1_triathlete", "p2_chronic", "p3_athlete", "p4_caregiver")
OUT = ROOT / "results" / "capture"
FINDINGLIKE = {"symptom", "injury", "side_effect", "condition", "food_reaction"}
MEDKINDS = {"medication_start", "medication_stop", "dose_change", "medication_taking", "missed_dose"}
EXPECTED_KINDS = {
    **{k: {"finding", "diagnosis"} for k in ("symptom", "injury", "side_effect", "condition")},
    "food_reaction": {"finding", "allergy", "exposure"}, **{k: {"medication"} for k in MEDKINDS},
    "food": {"exposure", "lifestyle"}, "sleep": {"lifestyle", "finding"}, "exercise": {"lifestyle", "finding"},
    "mood": {"lifestyle", "finding", "diagnosis"}, "allergy": {"allergy"}, "measurement": {"measurement"},
    "care_contact": {"care_event"}, "other": set(vocab.KINDS),
}


def world(persona: str) -> tuple[dict, list[dict], dict]:
    base = ROOT / "eval" / "world_v4" / persona
    timeline = yaml.safe_load(open(base / "timeline.yaml", encoding="utf-8"))
    convs = sorted((json.load(open(f, encoding="utf-8")) for f in glob.glob(str(base / "conversations" / "*.json"))),
                   key=lambda c: (c["date"], c["id"]))
    bundle = json.load(open(base / "ehr_bundle.json", encoding="utf-8"))
    return timeline, convs, bundle


# --- run -----------------------------------------------------------------------------------------------------------
def run(run_id: str, personas: list[str]) -> None:
    out = OUT / run_id
    out.mkdir(parents=True, exist_ok=True)
    llm, gate = LLM(run_id=f"capture-{run_id}"), Gate(run_id=f"capture-{run_id}")
    for p in personas:
        path = out / f"{p}.sqlite"
        path.unlink(missing_ok=True)
        store = Store(path)
        store.add_person(p)
        _, convs, bundle = world(p)
        ehr.import_bundle(bundle, p, store, llm)
        records = []
        for c in convs:
            try:
                rec = capture(c, p, store, llm, gate)
            except Exception as e:  # noqa: BLE001 - one failing conversation never stops the run
                rec = {"conversation": c["id"], "status": "error", "error": f"{type(e).__name__}: {e}"}
            records.append(rec)
            print(f"{p} {c['id']}: {rec['status']}", flush=True)
        (out / f"{p}.records.json").write_text(json.dumps(records, indent=1, default=str), encoding="utf-8")
    print(f"billed ${llm.cost:.4f} (extraction) + ${gate.cost:.4f} (gate)")


# --- score ---------------------------------------------------------------------------------------------------------
def _drug_key(name: str | None) -> str | None:
    if not name:
        return None
    first = name.split("(")[0].strip()
    ing = rxnorm.approximate_ingredient(first)
    return (ing["name"] if ing else first).lower()


_STOP = set("a an the and or of in on at to for with my his her their from after before was is had has been".split())


def _words(text: str) -> set[str]:
    return {w.strip(".,;:()'\"").lower() for w in (text or "").split()} - _STOP - {""}


def _match(f: dict, hit: tuple[dict, dict]) -> float:
    """How well a mention's item fits a timeline fact: the drug for medications, else shared words."""
    it, m = hit
    if f["kind"] in MEDKINDS and it["kind"] == "medication":
        return 10.0 if it["title"].lower() == _drug_key(f.get("drug")) else 1.0
    fw = _words(f"{f.get('description')} {f.get('body_site') or ''}")
    iw = _words(f"{it['title']} {it.get('body_site') or ''} {m.get('note') or ''} "
                + " ".join(e["quote"] for e in m["evidence"]))
    return len(fw & iw) / (len(fw) or 1)


def _problem(k: tuple) -> tuple:
    """A timeline episode's problem, without its date ("e_shoulder_2026_jul" → "e_shoulder")."""
    if k[0] != "episode":
        return k
    import re
    return (k[0], re.sub(r"_(19|20)\d\d.*$", "", k[1]))


def _unique(hits: list[tuple[dict, dict]]) -> list[tuple[dict, dict]]:
    seen, out = set(), []
    for it, m in hits:
        if m["id"] not in seen:
            seen.add(m["id"])
            out.append((it, m))
    return out


JUDGE_SYSTEM = """You check a health-memory system against ground truth. For each FACT (what the person really said),
you get the MENTIONS the system stored from the same messages, numbered. Answer which mention records this fact: the
same thing, even if worded differently, less detailed, or split across items (pick the main one). A mention about a
different thing said in the same message does not count. Answer 0 when none records it.
Reply with JSON only: {"answers": [{"fact": "<fact id>", "mention": <number or 0>}]}"""
JUDGE_SCHEMA = {"type": "object", "properties": {"answers": {"type": "array", "items": {"type": "object", "properties": {
    "fact": {"type": "string"}, "mention": {"type": "integer"}}, "required": ["fact", "mention"]}}},
    "required": ["answers"]}


def _judge(persona: str, run_id: str, facts: list[dict], candidates: dict) -> dict[str, int]:
    """Sonnet (headless Claude Code, cached) decides which stored mention, if any, records each fact."""
    llm = LLM(backend="claude_cli", model="sonnet", run_id=f"capture-judge-{run_id}")
    out: dict[str, int] = {}
    for i in range(0, len(facts), 15):
        blocks = []
        for f in facts[i:i + 15]:
            lines = [f"FACT {f['id']} ({f['kind']}, {f.get('date')}): {f['description']}"]
            for n, (it, m) in enumerate(candidates[f["id"]], 1):
                bits = [f"{it['kind']} '{it['title']}'", m["state"], m.get("date") or "", m.get("dose") or "",
                        (m.get("value") or "") + (" " + m["unit"] if m.get("unit") else ""), m.get("note") or ""]
                quote = " | ".join(e["quote"] for e in m["evidence"])
                lines.append(f"  {n}. " + " · ".join(b for b in bits if b) + f" — quote: \"{quote}\"")
            blocks.append("\n".join(lines))
        reply = llm.json(JUDGE_SYSTEM, "\n\n".join(blocks), JUDGE_SCHEMA, max_tokens=2000, tag="capture.judge")["data"]
        for a in reply.get("answers") or []:
            fid, n = a.get("fact"), a.get("mention")
            if fid in candidates and isinstance(n, int) and 0 <= n <= len(candidates[fid]):
                out[fid] = n
    for f in facts:
        out.setdefault(f["id"], 0)
    return out


def _expected_groups(f: dict) -> set[str]:
    cats: set[str] = set()
    if f.get("icd10"):
        cats |= codes.from_codes([("icd10cm", f["icd10"])], f.get("description") or "")
    if f.get("loinc"):
        cats |= codes.from_codes([("loinc", f["loinc"])], f.get("description") or "")
    if f.get("drug") and f.get("kind") in MEDKINDS:
        ing = rxnorm.approximate_ingredient(f["drug"].split("(")[0].strip())
        if ing:
            info = rxnorm.product_info(ing["rxcui"], ing["name"])
            cats |= codes.from_codes([("atc", a["id"]) for a in info.get("atc") or []])
    if f.get("kind") == "mood":
        cats.add("life_mood")
    return {g for c in cats if (g := vocab.group_of(c))}


def _load_v7(persona: str, run_id: str) -> tuple[list, dict]:
    store = Store(OUT / run_id / f"{persona}.sqlite")
    out = []
    for it in store.items(persona):
        for m in store.mentions(it["id"]):
            if m["asserted_by"] == "patient":
                keys = {e["message"].replace("/", ":", 1) for e in m["evidence"] if e.get("message")}   # conv/msg
                out.append((it, m, keys))
    return out, {it["id"]: it["title"] for it in store.items(persona)}


def _load_v6(persona: str) -> tuple[list, dict]:
    rows = json.load(open(OUT / "v6" / f"{persona}.json", encoding="utf-8"))
    out, titles = [], {}
    for n, r in enumerate(rows):
        it = {"id": r["item"], "kind": r["kind"], "title": r["title"], "categories": set(r["categories"]),
              "body_site": None}
        m = {"id": f"v6-{n}", "state": r["state"], "date": r.get("date"), "dose": r.get("dose"),
             "value": None if r.get("value") is None else str(r["value"]), "unit": r.get("unit"), "note": r.get("note"),
             "evidence": [{"quote": r["quote"]}]}
        out.append((it, m, set(r["messages"])))
        titles.setdefault(r["item"], r["title"])
    return out, titles


def score_persona(persona: str, run_id: str) -> dict:
    timeline, convs, _ = world(persona)
    mentions, titles = _load_v6(persona) if run_id == "v6" else _load_v7(persona, run_id)
    facts = [f for f in timeline["facts"] if f.get("said_in")]
    patient = [f for f in facts if f["about"] == "patient"]
    patient_msgs = {m for f in patient for m in f["said_in"]}
    other_msgs = {m for f in facts if f["about"] != "patient" for m in f["said_in"]}
    distractor_msgs = {f"{c['id']}:{lab['message_id']}" for c in convs for lab in c.get("labels") or []
                       if lab.get("distractor")}

    # every patient-asserted mention, by the messages it quotes
    by_msg: dict[str, list[tuple[dict, dict]]] = {}
    for it, m, keys in mentions:
        for k in keys:
            by_msg.setdefault(k, []).append((it, m))

    captured, kind_ok, sens_total, sens_ok, sens_missed, misses = {}, 0, 0, 0, 0, []
    candidates: dict[str, list[tuple[dict, dict]]] = {}
    sens_pending: dict[str, tuple[set, dict]] = {}
    sens_fail: list[dict] = []
    for f in patient:
        hits = [h for k in f["said_in"] for h in by_msg.get(k, [])]
        groups = _expected_groups(f)
        if not hits:
            misses.append({"id": f["id"], "kind": f["kind"], "description": f["description"], "said_in": f["said_in"]})
            sens_missed += bool(groups)
            continue
        good = [h for h in hits if h[0]["kind"] in EXPECTED_KINDS.get(f["kind"], set(vocab.KINDS))]
        best = max(good or hits, key=lambda h: _match(f, h))      # one message can state several facts
        captured[f["id"]] = best[0]["id"]
        kind_ok += bool(good)
        candidates[f["id"]] = _unique(hits)
        if groups:
            sens_total += 1
            sens_pending[f["id"]] = (groups, best[0])

    verdicts = _judge(persona, run_id, [fact for fact in patient if fact["id"] in candidates], candidates)
    judged = {}
    for fid, choice in verdicts.items():
        if choice:
            judged[fid] = candidates[fid][choice - 1][0]["id"]
    not_recorded = [{"id": fid, "description": next(x["description"] for x in patient if x["id"] == fid)[:90],
                     "mentions_in_its_messages": [h[0]["title"] for h in candidates[fid]]}
                    for fid, c in verdicts.items() if not c]
    captured = {**{k: v for k, v in captured.items() if k in judged}, **judged}   # identity scored on judged matches
    # sensitive categories are checked on the item the judge picked (else the best word match)
    for fid, (groups, best_item) in sens_pending.items():
        item = next((it for it, _ in candidates[fid] if it["id"] == judged.get(fid)), best_item)
        ok = groups <= {g for c in item["categories"] if (g := vocab.group_of(c))}
        sens_ok += ok
        if not ok:
            sens_fail.append({"id": fid, "groups": sorted(groups), "item": item["title"],
                              "categories": sorted(item["categories"])})

    # other people's health is allowed only as family history or an exposure, by role (ONTOLOGY rule 9)
    false = [{"item": it["title"], "kind": it["kind"], "messages": sorted(keys)} for it, m, keys in mentions
             if keys and not keys & patient_msgs and keys <= (other_msgs | distractor_msgs)
             and it["kind"] not in ("family_history", "exposure")]
    unlabelled = sum(1 for _, _, keys in mentions if keys and not keys & (patient_msgs | other_msgs | distractor_msgs))

    # identity
    fact_by_id = {f["id"]: f for f in patient}

    def key(f):
        if f["kind"] in MEDKINDS:
            return ("drug", _drug_key(f.get("drug")))
        return ("episode", f.get("episode") or f["id"])

    merges = merge_pairs = cont_pairs = cont_ok = recurrences = 0
    ids = [i for i in captured if fact_by_id[i]["kind"] in FINDINGLIKE | MEDKINDS]
    for a, b in itertools.combinations(ids, 2):
        fa, fb = fact_by_id[a], fact_by_id[b]
        same_item = captured[a] == captured[b]
        same_class = (fa["kind"] in MEDKINDS) == (fb["kind"] in MEDKINDS)
        if same_item:
            merge_pairs += 1
            if key(fa) != key(fb):
                if _problem(key(fa)) == _problem(key(fb)):
                    recurrences += 1     # flares of one recurring problem joined (allowed by rule 6.6 when linked)
                else:
                    merges += 1
        if same_class and key(fa) == key(fb) and (fa["kind"] in MEDKINDS or
                                                  (fa["kind"] == fb["kind"] or {fa["kind"], fb["kind"]} <= {"symptom", "injury"})):
            cont_pairs += 1
            cont_ok += same_item
    by_item: dict[str, list[str]] = {}
    for i in ids:
        by_item.setdefault(captured[i], []).append(i)
    merged = [{"item": titles.get(iid, iid), "facts": [[i, fact_by_id[i]["kind"], str(key(fact_by_id[i])[1]),
                                                            fact_by_id[i]["description"][:60]] for i in fs]}
              for iid, fs in by_item.items() if len({key(fact_by_id[i]) for i in fs}) > 1]
    return {"persona": persona, "patient_facts": len(patient), "captured": len(candidates), "merged_items": merged,
            "captured_judged": len(judged), "judged_not_recorded": not_recorded, "sensitive_failures": sens_fail,
            "kind_ok": kind_ok, "sensitive_facts": sens_total, "sensitive_ok": sens_ok, "sensitive_missed": sens_missed,
            "false_captures": false, "unlabelled_mentions": unlabelled, "patient_mentions": len(mentions),
            "same_item_pairs": merge_pairs, "merge_errors": merges, "recurrence_joins": recurrences, "continuity_pairs": cont_pairs,
            "continuity_ok": cont_ok, "misses": misses,
            "items": len(titles)}


def score(run_id: str, personas: list[str]) -> None:
    rows = [score_persona(p, run_id) for p in personas]
    tot = {k: sum(r[k] for r in rows) for k in ("patient_facts", "captured", "captured_judged", "kind_ok", "sensitive_facts",
                                                "sensitive_ok", "sensitive_missed", "same_item_pairs", "merge_errors", "recurrence_joins",
                                                "continuity_pairs", "continuity_ok", "unlabelled_mentions",
                                                "patient_mentions")}
    tot["false_captures"] = sum(len(r["false_captures"]) for r in rows)
    (OUT / run_id / "score.json").write_text(json.dumps({"total": tot, "personas": rows}, indent=1), encoding="utf-8")
    for r in rows:
        print(f"{r['persona']}: recall {r['captured']}/{r['patient_facts']}, kind ok {r['kind_ok']}, "
              f"sensitive {r['sensitive_ok']}/{r['sensitive_facts']}, false {len(r['false_captures'])}, "
              f"merges {r['merge_errors']}/{r['same_item_pairs']}, continuity {r['continuity_ok']}/{r['continuity_pairs']}")
    t = tot
    print(f"TOTAL: fact recall {t['captured']}/{t['patient_facts']} = {t['captured'] / t['patient_facts']:.1%} "
          f"(judged {t['captured_judged']} = {t['captured_judged'] / t['patient_facts']:.1%}); "
          f"kind ok {t['kind_ok']}/{t['captured']}; sensitive {t['sensitive_ok']}/{t['sensitive_facts']} "
          f"(+{t['sensitive_missed']} sensitive facts missed); "
          f"false captures {t['false_captures']}; unlabelled mentions {t['unlabelled_mentions']}/{t['patient_mentions']}; "
          f"merge errors {t['merge_errors']}/{t['same_item_pairs']} (+{t['recurrence_joins']} recurrence joins); continuity {t['continuity_ok']}/{t['continuity_pairs']}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["run", "score"])
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--personas", nargs="*", default=list(DEV))
    a = ap.parse_args()
    (run if a.mode == "run" else score)(a.run_id, a.personas)


if __name__ == "__main__":
    main()
