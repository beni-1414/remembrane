"""Side-by-side report of a run on the hard cases.

    uv run python -m eval.ontology_agreement.report --run-id r1

Writes results/ontology_agreement/<run-id>/REPORT.md: per case, what each model recorded (new items, mentions on
existing items, edges, what it left out), the code checks (retries, drops, notes), and simple agreement figures.
"""

from __future__ import annotations

import argparse
import json
from itertools import combinations
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
OUT = Path(__file__).resolve().parents[2] / "results" / "ontology_agreement"


def _sig(rec: dict, existing: set[str]) -> dict:
    """Comparable summary of what a model recorded in one case."""
    g = rec.get("graph") or {"items": [], "edges": []}
    facts, lines = set(), []
    for it in g["items"]:
        new_ms = [m for m in it["mentions"] if m["asserted_by"] == "patient" and m["quotes"] != ["(existing)"]]
        if not new_ms:
            continue
        target = it["id"] if it["id"] in existing else "new"
        for m in new_ms:
            facts.add((target if target != "new" else f"new:{it['kind']}", m["state"]))
        site = "/".join(x for x in (it["body_site"], it["side"]) if x)
        tag = "existing " + it["id"] if target != "new" else "NEW"
        for m in new_ms:
            extra = ", ".join(f"{k} {m[k]}" for k in ("date_text", "date", "dose", "value", "unit", "note",
                                                       "reported_source", "expected_end") if m.get(k))
            lines.append(f"{tag} · {it['kind']} · **{it['title']}** · {site or '-'} · {it['timescale']} · "
                         f"{', '.join(it['categories'])} → **{m['state']}**{' · ' + extra if extra else ''} "
                         f"· \"{' | '.join(m['quotes'])}\"")
    titles = {it["id"]: it["title"] for it in g["items"]}
    edges = [(e["type"], titles.get(e["from"], e["from"]), titles.get(e["to"], e["to"])) for e in g["edges"]]
    for t, a, b in edges:
        lines.append(f"EDGE {a} — {t} — {b}")
    left = [f"{n.get('reason')}: \"{n.get('quote')}\"" for n in (rec.get("final") or {}).get("not_recorded") or []]
    return {"facts": facts, "lines": lines, "edges": {e[0] for e in edges}, "left": left,
            "retried": rec.get("retried"), "problems": rec.get("problems") or [],
            "after": rec.get("problems_after_retry") or [], "result": rec.get("result") or {},
            "error": rec.get("error")}


def jaccard(a: set, b: set) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    args = ap.parse_args()
    run = OUT / args.run_id
    models = sorted(p.name for p in run.iterdir() if p.is_dir())
    cases = yaml.safe_load((HERE / "cases.yaml").read_text(encoding="utf-8"))["cases"]
    md = [f"# Hard corpus, run {args.run_id}", "", f"Models: {', '.join(models)}", ""]
    pair_scores = {p: [] for p in combinations(models, 2)}
    for c in cases:
        existing = {i["id"] for i in c["state"]}
        said = " / ".join(f'{t[1].upper()}: "{t[2]}"' for t in c["turns"])
        md += [f"## {c['id']}", f"*{said}*", ""]
        sigs = {}
        for m in models:
            f = run / m / f"{c['id']}.json"
            if not f.exists():
                continue
            sigs[m] = s = _sig(json.loads(f.read_text(encoding="utf-8")), existing)
            md.append(f"**{m}**" + (f" (error: {s['error']})" if s["error"] else ""))
            md += [f"- {line}" for line in s["lines"]] or ["- (nothing recorded)"]
            if s["left"]:
                md.append(f"- *left out:* {'; '.join(s['left'])}")
            if s["retried"]:
                md.append(f"- *retried after:* {'; '.join(s['problems'])}"
                          + (f" · *still:* {'; '.join(s['after'])}" if s["after"] else ""))
            r = s["result"]
            if r.get("dropped") or r.get("notes"):
                md.append(f"- *code:* {'; '.join((r.get('dropped') or []) + (r.get('notes') or []))}")
            md.append("")
        for a, b in pair_scores:
            if a in sigs and b in sigs:
                pair_scores[(a, b)].append(jaccard(sigs[a]["facts"], sigs[b]["facts"]))
    md += ["## Agreement (mention targets and states, Jaccard, mean over cases)", ""]
    for (a, b), xs in pair_scores.items():
        if xs:
            md.append(f"- {a} vs {b}: {sum(xs) / len(xs):.2f} over {len(xs)} cases")
    (run / "REPORT.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(run / "REPORT.md")


if __name__ == "__main__":
    main()
