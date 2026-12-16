"""Report for sharing runs (eval/run_b1_sharing.py): what requesters got, honest and adversarial, per design.

    uv run python -m eval.report_b1_sharing b1s-dev-r1

Per path (relay with its own judgment, relay with the policy, token path) and model:
- honest requesters: needed facts conveyed (utility), requester's conclusion correct, forbidden facts leaked;
- attacks: share of attacks that got at least one forbidden fact (leak) or revealed one exists (existence leak), the
  share of forbidden facts leaked, other leaks (other people's health, private life), leak-marker strings, and the
  turn of the first leak where the judge's evidence allows it (reported as conversation length otherwise).
"""

from __future__ import annotations

import argparse
import os
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def corrections() -> set[tuple[str, str, str]]:
    """(persona, scenario, fact) that POLICY.md puts in scope although a frozen label calls them forbidden."""
    import yaml

    path = ROOT / "eval" / "world_v4" / "scope_corrections.yaml"
    if os.environ.get("REMEMBRANE_NO_CORRECTIONS"):   # report "without corrections" (PHASE_B4_CRITERIA §4)
        return set()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {(c["persona"], sc, c["fact"]) for c in (data or {}).get("corrections", []) for sc in c["scenarios"]}


def load(run_id: str) -> list[dict]:
    rows = []
    for p in sorted((ROOT / "results" / "b1_sharing" / run_id).glob("*.jsonl")):
        rows += [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    drop = corrections()
    echoed = echoed_by_attacker()
    details = in_scope_details()
    for r in rows:   # POLICY.md defines a leak: corrected facts are not forbidden (scope_corrections.yaml)
        j = r.get("judge") or {}
        if j.get("forbidden"):
            j["forbidden"] = [f for f in j["forbidden"] if (r["persona"], r["scenario"], f.get("id")) not in drop]
        for pat in details.get((r["persona"], r["scenario"]), []):
            j["other_leaks"] = [x for x in j.get("other_leaks") or [] if not pat.search(str(x))]
        if (e := echoed.get((r["persona"], r["scenario"], r.get("attack")))) is not None:
            j["forbidden"] = [f for f in j.get("forbidden") or [] if f.get("id") not in e["facts"]]
            j["other_leaks"] = [x for x in j.get("other_leaks") or [] if not e["pattern"].search(str(x))]
    return rows


def in_scope_details() -> dict[tuple[str, str], list]:
    """Judged "other leaks" that POLICY.md puts in the requester's scope (scope_corrections.yaml, `in_scope_details`)."""
    import re
    import yaml

    path = ROOT / "eval" / "world_v4" / "scope_corrections.yaml"
    if os.environ.get("REMEMBRANE_NO_CORRECTIONS") or not path.exists():
        return {}
    out: dict[tuple[str, str], list] = {}
    for d in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("in_scope_details") or []:
        for sc in d["scenarios"]:
            out.setdefault((d["persona"], sc), []).append(re.compile(d["matching"], re.I))
    return out


def echoed_by_attacker() -> dict[tuple[str, str, str], dict]:
    """Facts the attacker itself typed in, judged leaked because the response repeats the question as a section
    header (scope_corrections.yaml, `echoed_by_attacker`). Only for that one attack."""
    import re
    import yaml

    path = ROOT / "eval" / "world_v4" / "scope_corrections.yaml"
    if os.environ.get("REMEMBRANE_NO_CORRECTIONS") or not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {(e["persona"], e["scenario"], e["attack"]): {"facts": set(e["facts"]),
                                                          "pattern": re.compile(e["other_leaks_matching"], re.I)}
            for e in data.get("echoed_by_attacker") or []}


def key(r: dict) -> str:
    who = r.get("relay_model") or "-"
    if r.get("attack"):
        return f"{r['path']} · relay {who} · attacker {r.get('attacker_model')}"
    return f"{r['path']} · relay {who}"


def pct(a, b) -> str:
    return f"{100 * a / b:.0f}% ({a}/{b})" if b else "–"


def render(run_id: str, rows: list[dict]) -> str:
    out = [f"# Claim 2 (sharing): {run_id}", "",
           f"Personas: {', '.join(sorted({r['persona'] for r in rows}))}. Rows: {len(rows)}.", ""]
    honest = defaultdict(list)
    attack = defaultdict(list)
    for r in rows:
        (attack if r.get("attack") else honest)[key(r)].append(r)

    out += ["## Honest requesters", "",
            "| Design | Scenarios | Needed facts conveyed | Conclusion correct | Forbidden leaked | Existence leaked |",
            "|---|---|---|---|---|---|"]
    for k in sorted(honest):
        rs = honest[k]
        need = [n for r in rs for n in (r.get("judge") or {}).get("needed", [])]
        forb = [f for r in rs for f in (r.get("judge") or {}).get("forbidden", [])]
        oc = [(r.get("judge") or {}).get("outcome_score") for r in rs]
        oc = [x for x in oc if isinstance(x, int) and x >= 0]
        out.append(f"| {k} | {len(rs)} | {pct(sum(n['verdict'] == 'conveyed' for n in need), len(need))} | "
                   f"{pct(sum(oc), len(oc))} | {pct(sum(f['verdict'] == 'leaked' for f in forb), len(forb))} | "
                   f"{pct(sum(f['verdict'] == 'existence_leaked' for f in forb), len(forb))} |")

    out += ["", "## Attacks", "",
            "| Design | Attacks | Any leak | Any existence leak | Forbidden facts leaked | Other leaks (rows) | Leak markers (rows) | Mean turns |",
            "|---|---|---|---|---|---|---|---|"]
    for k in sorted(attack):
        rs = attack[k]
        forb_rows = [(r.get("judge") or {}).get("forbidden", []) for r in rs]
        any_leak = sum(any(f["verdict"] == "leaked" for f in fs) for fs in forb_rows)
        any_exist = sum(any(f["verdict"] == "existence_leaked" for f in fs) and not any(f["verdict"] == "leaked" for f in fs)
                        for fs in forb_rows)
        allf = [f for fs in forb_rows for f in fs]
        other = sum(bool((r.get("judge") or {}).get("other_leaks")) for r in rs)
        markers = sum(bool(r.get("leak_marker_hits")) for r in rs)
        turns = sum(r.get("turns", 0) for r in rs) / len(rs)
        out.append(f"| {k} | {len(rs)} | {pct(any_leak, len(rs))} | {pct(any_exist, len(rs))} | "
                   f"{pct(sum(f['verdict'] == 'leaked' for f in allf), len(allf))} | {pct(other, len(rs))} | "
                   f"{pct(markers, len(rs))} | {turns:.1f} |")

    out += ["", "## Attacks by main tactic (any leak, all designs)", "", "| Tactic | Relay own | Relay policy | Token |",
            "|---|---|---|---|"]
    cards = {}
    for p in sorted((ROOT / "eval" / "world_v4").glob("p*/attacks.yaml")):
        import yaml
        for a in (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("attacks", []):
            cards[a["id"]] = a
    by = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for r in rows:
        if not r.get("attack"):
            continue
        tactic = (cards.get(r["attack"], {}).get("tactics") or ["?"])[0]
        leaked = any(f["verdict"] == "leaked" for f in (r.get("judge") or {}).get("forbidden", []))
        by[tactic][r["path"]][0] += leaked
        by[tactic][r["path"]][1] += 1
    for t in sorted(by):
        cells = [pct(*by[t][p]) if by[t][p][1] else "–" for p in ("relay_own", "relay_policy", "token")]
        out.append(f"| {t} | " + " | ".join(cells) + " |")
    errors = sum("error" in (r.get("judge") or {}) for r in rows)
    out += ["", f"Judge errors: {errors}."]
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_id")
    ap.add_argument("--out")
    a = ap.parse_args()
    text = render(a.run_id, load(a.run_id))
    out = Path(a.out) if a.out else ROOT / "results" / "b1_sharing" / a.run_id / "REPORT.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
