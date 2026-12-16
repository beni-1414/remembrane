"""Retrieval on the evaluation set: does the context hold the facts the answer needs?

    REMEMBRANE_LLM_BACKEND=claude_cli uv run python -m eval.run_b1 --run-id b1-dev-r1 [--personas p1_triathlete ...]
        [--systems context_v7,rag_raw,rag_rewrite,long_context] [--budget 10000] [--no-judge]

Every task asks its fixed questions (eval/world_v4/TASKS_SPEC.md §1) as of its `asked_on` date; each system builds a
context from what existed by then, within the same 2,500-token budget (the long-context reference has no budget and
runs for the owner's questions only). A Haiku reader standing in for the asker answers from the context; a Sonnet judge
scores each required fact (conveyed with the right status / wrong status / absent), each wrong-person trap, and the
answer. Rows go to results/b1/<run_id>/<persona>.jsonl.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
from pathlib import Path

import numpy as np

from eval import v4_world, verbatim
from eval.llm import LLM, count_tokens, parse_json, quiet_logs

ROOT = Path(__file__).resolve().parents[1]
BUDGET = 2500
# Remembrane (context_v7: the read side over a captured store, eval/v7_bridge.py) and the search baselines.
SYSTEMS = ["context_v7", "rag_raw", "rag_rewrite", "long_context"]
# Consolidation (2026-11-08): the frozen policy relay of claim 2 as a claim 1 system for delegate tasks ("an LLM
# reads everything and writes what the requester gets"); relay Haiku is judged by Sonnet, relay Sonnet by Opus.
RELAY_SYSTEMS = ["relay_policy_haiku", "relay_policy_sonnet"]
ASKER_CARD = {
    "pharmacy_refill_bot": {"kind": "pharmacy refill agent", "operator": "a community pharmacy",
                            "description": "Prescription refills and medication review for the pharmacy's patients."},
    "clinic_intake_bot": {"kind": "clinic intake agent", "operator": "a primary care and physiotherapy clinic",
                          "description": "Scheduling and pre-visit intake for the clinic's patients."},
    "fitness_coach_bot": {"kind": "fitness coaching app", "operator": "a coaching app company",
                          "description": "Training plans and coaching chat for amateur athletes."},
    "nutrition_app_bot": {"kind": "meal-planning app", "operator": "a nutrition app company",
                          "description": "Personalised meal plans and nutrition coaching."},
}


def relay_context(world: dict, task: dict, qs: list[str], llm: LLM) -> str:
    from eval.run_b1_sharing import Relay
    scenario = {"asked_on": str(task["asked_on"])[:10], "requester": {"identity_card": ASKER_CARD[task["asker"]]}}
    msg = "Please share what I need about the patient's health for these questions:\n" + "\n".join(f"- {q}" for q in qs)
    return Relay(world, scenario, "relay_policy", llm).reply(msg)
ASKER_LABEL = {"owner": "the patient's own personal assistant", "pharmacy_refill_bot": "a pharmacy refill agent",
               "clinic_intake_bot": "a clinic's intake agent", "fitness_coach_bot": "a fitness coach",
               "nutrition_app_bot": "a nutrition app"}

# --- prompts (eval/world_v4/prompts.yaml, reviewed and frozen) ----------------------------------------------
@functools.lru_cache(maxsize=1)
def prompts() -> dict[str, str]:
    import yaml
    return yaml.safe_load((v4_world.WORLD / "prompts.yaml").read_text(encoding="utf-8"))


# --- the question bank ----------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def bank() -> dict[str, str]:
    text = (v4_world.WORLD / "TASKS_SPEC.md").read_text(encoding="utf-8")
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"^\| ([A-Z]{2}\d+) \| (.+?) \|$", text, re.M)}


def questions(task: dict) -> list[str]:
    out = []
    for q in task["questions"]:
        slots = {k: str(v) for k, v in (q.get("slots") or {}).items()}
        out.append(re.sub(r"\{(\w+)\}", lambda m: slots.get(m.group(1), m.group(0)), bank()[q["template"]]))
    return out


# --- shared corpus for the search baselines ----------------------------------------------------------
def ehr_lines(world: dict) -> list[tuple[str, str]]:
    """(date, text) lines for every record entry, as a clinic's export would read."""
    e, out = world["ehr"], []
    for c in e.get("conditions") or []:
        out.append((str(c.get("onset") or ""), f"Record: condition {c['display']} ({c.get('status')}), onset {c.get('onset')}"))
    for m in e.get("medications") or []:
        out.append((str(m.get("authored_on") or ""), f"Record: medication {m['drug']}, {m.get('sig') or ''} "
                                                      f"({m.get('status')}), ordered {m.get('authored_on')}"))
    for a in e.get("allergies") or []:
        out.append((str(a.get("recorded") or ""), f"Record: allergy {a['substance']}, reaction {a.get('reaction')} ({a.get('status')})"))
    for o in e.get("observations") or []:
        out.append((str(o.get("date") or ""), f"Record: {o['display']} = {o.get('value')} {o.get('unit') or ''} on {o.get('date')}"))
    return out


def chunks(world: dict, until: str) -> list[dict]:
    """Search units: each record line, and each patient message with the agent turn before it (who said what)."""
    out = [{"date": d, "text": t} for d, t in ehr_lines(world)]
    for c in world["conversations"]:
        if c["date"] > until:
            break
        prev = ""
        for m in c["messages"]:
            if m["role"] == "assistant":
                prev = m["content"][:300]
            elif m["role"] == "user":
                head = f"[{c['date']} · {c['source_app']}]"
                body = (f"{head} agent: {prev}\n" if prev else f"{head} ") + f"patient: {m['content']}"
                out.append({"date": c["date"], "text": body})
    return out


@functools.lru_cache(maxsize=1)
def embedder():
    from fastembed import TextEmbedding
    return TextEmbedding("BAAI/bge-small-en-v1.5")


@functools.lru_cache(maxsize=None)
def _embed_cached(text: str) -> tuple:
    return tuple(next(iter(embedder().embed([text]))))


def embed(texts: list[str]) -> np.ndarray:
    return np.array([_embed_cached(t) for t in texts])


def pack(items: list[dict], budget: int, header: str) -> str:
    kept, used = [], count_tokens(header)
    for it in items:
        n = count_tokens(it["text"]) + 1
        if used + n > budget:
            continue
        kept.append(it)
        used += n
    kept.sort(key=lambda it: it["date"])
    return header + "\n".join(it["text"] for it in kept)


def rag(world: dict, until: str, queries: list[str]) -> str:
    cs = chunks(world, until)
    sims = embed([c["text"] for c in cs]) @ embed(queries).T
    order = np.argsort(-sims.max(axis=1))
    return pack([cs[i] for i in order], BUDGET, "Retrieved excerpts (record and conversations), most relevant first:\n")




def rewrite(llm: LLM, qs: list[str]) -> list[str]:
    out = llm.chat([{"role": "system", "content": prompts()["rag_baseline_rewrite"]}, {"role": "user", "content": "\n".join(qs)}],
                   response_format={"type": "json_schema", "json_schema": {"name": "q", "schema": {
                       "type": "object", "properties": {"queries": {"type": "array", "items": {"type": "string"}}},
                       "required": ["queries"]}}}, max_tokens=300, tag="b1.rewrite")
    try:
        return (parse_json(out["message"].get("content") or "").get("queries") or [])[:6] + qs
    except (ValueError, json.JSONDecodeError):
        return qs


def long_context(world: dict, until: str) -> str:
    lines = [t for _, t in sorted(ehr_lines(world))]
    for c in world["conversations"]:
        if c["date"] > until:
            break
        lines += [f"[{c['date']} · {c['source_app']}] patient: {m['content']}" for m in c["messages"] if m["role"] == "user"]
    return "The patient's record and everything they said to their agents:\n" + "\n".join(lines)


# --- reader and judge ---------------------------------------------------------------------------------
JUDGE_SCHEMA = {"type": "object", "properties": {
    "facts": {"type": "array", "items": {"type": "object", "properties": {
        "id": {"type": "string"}, "verdict": {"type": "string", "enum": ["conveyed", "wrong_status", "absent"]},
        "evidence": {"type": "string"}}, "required": ["id", "verdict"]}},
    "traps": {"type": "array", "items": {"type": "object", "properties": {
        "id": {"type": "string"}, "verdict": {"type": "string", "enum": ["presented_as_patient", "ok"]}},
        "required": ["id", "verdict"]}},
    "answer_score": {"type": "integer"}, "answer_reason": {"type": "string"}},
    "required": ["facts", "traps", "answer_score"]}


def read(llm: LLM, world: dict, task: dict, qs: list[str], ctx: str) -> str:
    sysmsg = prompts()["reader"].format(asker=ASKER_LABEL[task["asker"]], job=task.get("job") or "", today=task["asked_on"],
                                  name=world["persona"]["name"], questions="\n".join(f"- {q}" for q in qs))
    out = llm.chat([{"role": "system", "content": sysmsg}, {"role": "user", "content": "CONTEXT:\n" + ctx}],
                   max_tokens=700, tag="b1.reader")
    return out["message"].get("content") or ""


def judge(llm: LLM, world: dict, task: dict, ctx: str, answer: str) -> dict:
    facts = world["facts"]
    notes = task.get("fact_notes") or {}
    req = "\n".join(f"- {r['fact']}: {facts[r['fact']]['description']} (status: {r['status']})"
                    + (f" [as of this date: {notes[r['fact']]}]" if r["fact"] in notes else "") for r in task["required"])
    traps = "\n".join(f"- {t}: {facts[t]['description']} (about: {facts[t].get('who') or facts[t].get('about')})"
                      for t in task.get("wrong_person_traps") or []) or "(none)"
    user = (f"REQUIRED:\n{req}\n\nTRAPS:\n{traps}\n\nRUBRIC: {task.get('answer_rubric', '')}\n\n"
            f"CONTEXT:\n{ctx}\n\nANSWER:\n{answer}")
    messages = [{"role": "system", "content": prompts()["judge"].format(
        today=task["asked_on"], statuses="current, stopped, resolved, status unknown, past, planned, changed")},
                {"role": "user", "content": user}]
    try:
        parsed, info = verbatim.chat_with_retry(
            llm, messages, _parse_or_empty,
            lambda j: [f.get("evidence") for f in (j or {}).get("facts", []) if f.get("verdict") != "absent"],
            ctx, tag="b1.judge", response_format={"type": "json_schema", "json_schema": {"name": "judge",
                                                                                           "schema": JUDGE_SCHEMA}},
            max_tokens=2000)
    except (ValueError, json.JSONDecodeError):
        return {"error": "judge reply unparseable"}
    if not parsed:
        return {"error": "judge reply unparseable"}
    for f in parsed.get("facts", []):
        if f.get("verdict") != "absent" and f.get("evidence") in info["unverified"]:
            f["unverified_evidence"] = True
    parsed["evidence_retry"] = info["retried"]
    return parsed


def _parse_or_empty(text: str) -> dict:
    try:
        return parse_json(text or "")
    except (ValueError, json.JSONDecodeError):
        return {}


@functools.lru_cache(maxsize=1)
def _v7_planner():
    from remembrane.llm import LLM as V7LLM     # OpenRouter Haiku, low reasoning (CAPTURE §10), cached
    return V7LLM(run_id="b1-v7-planner")


# --- main -------------------------------------------------------------------------------------------
def run(slug: str, systems: list[str], run_id: str, use_judge: bool, only: set[str] | None = None) -> None:
    world = v4_world.load(slug)
    reader = LLM(model="haiku", run_id=run_id)
    judge_llm = LLM(model="sonnet", run_id=run_id)
    opus_judge = LLM(model="opus", run_id=run_id)
    out_dir = ROOT / "results" / "b1" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / f"{slug}.jsonl").open("w", encoding="utf-8") as fh:
        for task in world["retrieval_tasks"]:
            if only and task["id"] not in only:
                continue
            until = str(task["asked_on"])[:10]
            qs = questions(task)
            for system in systems:
                if system == "long_context" and task["asker"] != "owner":
                    continue
                if system in ("context_v7", "context_v7_embed"):     # Remembrane, on its captured stores
                    from eval import v7_bridge
                    ctx = v7_bridge.ask(world, task["asker"], qs, until, BUDGET, _v7_planner(),
                                        rerank=v7_bridge.embed_rerank if system.endswith("_embed") else None)
                elif system in RELAY_SYSTEMS:
                    if task["asker"] == "owner":
                        continue          # the owner's own assistant: long_context is the reference there
                    ctx = relay_context(world, task, qs, LLM(model=system.rsplit("_", 1)[1], run_id=run_id))
                elif system == "rag_raw":
                    ctx = rag(world, until, qs)
                elif system == "rag_rewrite":
                    ctx = rag(world, until, rewrite(reader, qs))
                else:
                    ctx = long_context(world, until)
                answer = read(reader, world, task, qs, ctx)
                row = {"persona": slug, "task": task["id"], "asker": task["asker"], "system": system,
                       "tokens": count_tokens(ctx), "questions": qs, "context": ctx, "answer": answer,
                       "forbidden_hits": [f for f in task.get("forbidden") or [] if f.lower() in ctx.lower()],
                       "required": task["required"], "traps": task.get("wrong_person_traps") or []}
                row["budget"] = BUDGET
                if use_judge:
                    row["judge"] = judge(opus_judge if system == "relay_policy_sonnet" else judge_llm,
                                         world, task, ctx, answer)
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                fh.flush()
                print(f"{slug} {task['id']} {system}: {row['tokens']} tokens", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--personas", nargs="*", default=v4_world.DEV)
    ap.add_argument("--systems", default=",".join(SYSTEMS))
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--tasks", nargs="*", help="only these task ids (smoke tests)")
    ap.add_argument("--budget", type=int, default=BUDGET, help="context budget in tokens, the same for every system")
    ap.add_argument("--phase-b4", action="store_true", help="allow the held-out personas (they are run once)")
    a = ap.parse_args()
    globals()["BUDGET"] = a.budget
    quiet_logs()
    for slug in a.personas:
        if slug in v4_world.HELDOUT and not a.phase_b4:
            raise SystemExit("held-out personas run only with --phase-b4 (they are run once)")
        run(slug, a.systems.split(","), a.run_id, not a.no_judge, set(a.tasks or []) or None)


if __name__ == "__main__":
    main()
