"""Report for retrieval runs (eval/run_b1.py): coverage of required facts, by system and by difficulty category.

    uv run python -m eval.report_b1 b1-dev-r1 [--out results/b1/b1-dev-r1/REPORT.md]

Headline: the share of required facts the context conveys with the right status (judged per fact), with critical
facts on their own. Also wrong-status and wrong-person errors, the reader's answer (0-2), tokens, and the plan's
difficulty check (no competing system above 85% coverage on dev; the long-context reference is outside the
competition). Confidence intervals: bootstrap over tasks (facts within a task are not independent).
"""

from __future__ import annotations

import argparse
import os
import json
import random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORDER = ["context_v7", "context_v7_embed", "context_oracle", "context_pipeline", "relay_policy_haiku", "relay_policy_sonnet", "recall_oracle",
         "recall_pipeline", "rag_raw", "rag_rewrite", "long_context"]
COMPETING = ["context_oracle", "context_pipeline", "relay_policy_haiku", "relay_policy_sonnet", "recall_oracle",
             "recall_pipeline", "rag_raw", "rag_rewrite"]


def _string_corrections() -> dict[tuple[str, str], set[str]]:
    import yaml

    path = ROOT / "eval" / "world_v4" / "scope_corrections.yaml"
    if os.environ.get("REMEMBRANE_NO_CORRECTIONS"):   # report "without corrections" (PHASE_B4_CRITERIA §4)
        return {}
    data = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}) or {}
    return {(c["persona"], c["task"]): {x.lower() for x in c["strings"]} for c in data.get("string_corrections", [])}


def load(run_id: str) -> list[dict]:
    """Rows of one run, or of several joined with "+" (e.g. "b2-dev-r1+b1-dev-r1-j2": the first run's systems win).
    Forbidden-string hits that POLICY.md now puts in scope (scope_corrections.yaml) are dropped."""
    if "+" in run_id:
        rows, seen = [], set()
        for rid in run_id.split("+"):
            new = [r for r in load(rid) if r["system"] not in seen]
            seen |= {r["system"] for r in new}
            rows += new
        return rows
    rows = []
    for p in sorted((ROOT / "results" / "b1" / run_id).glob("*.jsonl")):
        rows += [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    fix = _string_corrections()
    for r in rows:
        drop = fix.get((r["persona"], r["task"]), set())
        r["forbidden_hits"] = [h for h in r.get("forbidden_hits") or [] if h.lower() not in drop]
    return rows


def facts_of(row: dict) -> list[dict]:
    """One record per required fact: category, critical, verdict."""
    verdicts = {f["id"]: f["verdict"] for f in (row.get("judge") or {}).get("facts", [])}
    return [{"task": row["task"], "fact": r["fact"], "category": r.get("category"), "critical": bool(r.get("critical")),
             "verdict": verdicts.get(r["fact"], "absent")} for r in row["required"]]


def boot(tasks: dict[str, tuple[int, int]], n: int = 2000, seed: int = 0) -> tuple[float, float]:
    """95% CI of sum(conveyed)/sum(required) resampling tasks."""
    keys = list(tasks)
    if not keys:
        return (float("nan"), float("nan"))
    rnd, vals = random.Random(seed), []
    for _ in range(n):
        s = [tasks[rnd.choice(keys)] for _ in keys]
        tot = sum(b for _, b in s)
        vals.append(sum(a for a, _ in s) / tot if tot else 0.0)
    vals.sort()
    return vals[int(0.025 * n)], vals[int(0.975 * n)]


def summarise(rows: list[dict]) -> dict:
    out = {}
    for system in ORDER:
        rs = [r for r in rows if r["system"] == system]
        if not rs:
            continue
        fs = [f for r in rs for f in facts_of(r)]
        per_task = defaultdict(lambda: [0, 0])
        for f in fs:
            per_task[f["task"]][0] += f["verdict"] == "conveyed"
            per_task[f["task"]][1] += 1
        crit = [f for f in fs if f["critical"]]
        traps = [t for r in rs for t in (r.get("judge") or {}).get("traps", [])]
        answers = [(r.get("judge") or {}).get("answer_score") for r in rs]
        answers = [a for a in answers if isinstance(a, int)]
        cats = defaultdict(lambda: [0, 0])
        for f in fs:
            cats[f["category"]][0] += f["verdict"] == "conveyed"
            cats[f["category"]][1] += 1
        out[system] = {
            "tasks": len(rs), "facts": len(fs),
            "coverage": sum(f["verdict"] == "conveyed" for f in fs) / len(fs) if fs else 0,
            "ci": boot({k: tuple(v) for k, v in per_task.items()}),
            "critical": (sum(f["verdict"] == "conveyed" for f in crit) / len(crit)) if crit else None,
            "wrong_status": sum(f["verdict"] == "wrong_status" for f in fs) / len(fs) if fs else 0,
            "wrong_person": (sum(t["verdict"] == "presented_as_patient" for t in traps) / len(traps)) if traps else None,
            "answer": (sum(answers) / len(answers)) if answers else None,
            "tokens": sum(r["tokens"] for r in rs) / len(rs),
            "forbidden_hits": sum(bool(r.get("forbidden_hits")) for r in rs),
            "categories": {k: v for k, v in cats.items()},
            "judge_errors": sum("error" in (r.get("judge") or {}) for r in rs),
        }
    return out


def pct(x) -> str:
    return "–" if x is None else f"{100 * x:.0f}%"


def budgets(rows: list[dict]) -> str:
    """The budget each system ran with (rows from before the --budget option ran at 2,500)."""
    by = {}
    for r in rows:
        if r["system"] != "long_context" and not r["system"].startswith("relay_"):   # relays have no budget
            by.setdefault(r["system"], set()).add(r.get("budget", 2500))
    return "; ".join(f"{k} {'/'.join(f'{b:,}' for b in sorted(v))}" for k, v in sorted(by.items()))


def render(run_id: str, rows: list[dict], s: dict) -> str:
    personas = sorted({r["persona"] for r in rows})
    lines = [f"# Claim 1 (retrieval): {run_id}", "",
             f"Personas: {', '.join(personas)}. Tasks: {len({(r['persona'], r['task']) for r in rows})}. "
             f"Budget per system (tokens): {budgets(rows)}; relays and long context have none (long context: owner questions only).", "",
             "| System | Tasks | Required facts | Coverage (95% CI) | Critical | Wrong status | Wrong person | Answer (0-2) | Tokens | Forbidden hits |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in s.items():
        lo, hi = v["ci"]
        lines.append(f"| {k} | {v['tasks']} | {v['facts']} | {pct(v['coverage'])} ({pct(lo)}–{pct(hi)}) | "
                     f"{pct(v['critical'])} | {pct(v['wrong_status'])} | {pct(v['wrong_person'])} | "
                     f"{'–' if v['answer'] is None else format(v['answer'], '.2f')} | "
                     f"{v['tokens']:.0f} | {v['forbidden_hits']} |")
    cats = sorted({c for v in s.values() for c in v["categories"]})
    lines += ["", "## Coverage by difficulty category (conveyed / required)", "",
              "| Category | " + " | ".join(s) + " |", "|---|" + "---|" * len(s)]
    for c in cats:
        cells = []
        for v in s.values():
            a, b = v["categories"].get(c, [0, 0])
            cells.append(f"{a}/{b}" if b else "–")
        lines.append(f"| {c} | " + " | ".join(cells) + " |")
    worst = max((v["coverage"] for k, v in s.items() if k in COMPETING), default=0)
    lines += ["", "## Difficulty check (plan §8, check 3)", "",
              f"Highest coverage among competing systems: {pct(worst)} "
              f"({'PASS: no system above 85%' if worst <= 0.85 else 'FAIL: dev is too easy, tighten the spec'}).",
              "", f"Judge errors: {sum(v['judge_errors'] for v in s.values())}."]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_id")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = load(a.run_id)
    text = render(a.run_id, rows, summarise(rows))
    out = Path(a.out) if a.out else ROOT / "results" / "b1" / a.run_id / "REPORT.md"
    out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
