"""The gate set and its runs (docs/CAPTURE.md §4).

Sources:
- world conversations of P1–P6 (read-only; P7–P8 are held out and never read here). Health turns: the messages the
  world's timeline cites (`said_in`, about the patient, another person or a hypothetical). Messages labelled only as
  distractors (figures of speech) are not health turns;
- WildChat sample (data/gate/wildchat.jsonl, fetched by fetch_wildchat.py) and the seeded conversations
  (seeded.jsonl): health turns from the judge (judge_labels.json).

Split: dev = P1–P3 and even-numbered WildChat and seeded conversations; test = P4–P6 and the odd ones.

    python eval/gate/run.py --tune              # grid on dev → results/gate/dev_grid.json, picks W, O, T
    python eval/gate/run.py --test W O T        # once, on test → results/gate/test.json
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from remembrane import gate as gating  # noqa: E402
from remembrane.gate import Gate  # noqa: E402
from remembrane.ingest import cleanup  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "results" / "gate"
DEV_PERSONAS = ("p1_triathlete", "p2_chronic", "p3_athlete")
TEST_PERSONAS = ("p4_caregiver", "p5_runner", "p6_polypharmacy")
GRID_W, GRID_O = (4, 6, 8), (1, 2, 3)
GRID_T = (0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.7)
TARGET_CONV, TARGET_TURN = 0.98, 0.95


def load(split: str) -> list[dict]:
    """[{id, source, turns, health (set of message ids), distractor_only}] for one split."""
    out = []
    for p in (DEV_PERSONAS if split == "dev" else TEST_PERSONAS):
        t = yaml.safe_load(open(ROOT / "eval" / "world_v4" / p / "timeline.yaml", encoding="utf-8"))
        said: dict[str, set] = {}
        for f in t["facts"]:
            for s in f.get("said_in") or []:
                c, m = s.split(":")
                said.setdefault(c, set()).add(m)
        for fpath in sorted(glob.glob(str(ROOT / "eval" / "world_v4" / p / "conversations" / "*.json"))):
            raw = json.load(open(fpath, encoding="utf-8"))
            distract = any(lab.get("distractor") for lab in raw.get("labels") or [])
            out.append({"id": raw["id"], "source": "world", "turns": cleanup(raw, p).turns,
                        "health": said.get(raw["id"], set()), "distractor_only": distract and raw["id"] not in said})
    labels = json.load(open(HERE / "judge_labels.json", encoding="utf-8"))
    parity = 0 if split == "dev" else 1
    for name, path in (("wildchat", ROOT / "data" / "gate" / "wildchat.jsonl"), ("seeded", HERE / "seeded.jsonl")):
        rows = [json.loads(line) for line in open(path, encoding="utf-8")]
        for i, raw in enumerate(rows):
            if i % 2 != parity:
                continue
            src = name if name == "wildchat" else f"seeded_{raw['kind']}"
            out.append({"id": raw["id"], "source": src, "turns": cleanup({**raw, "date": "2026-11-01"}, "x").turns,
                        "health": set(labels[raw["id"]]), "distractor_only": raw.get("kind") == "neg"})
    return out


def score_all(convs: list[dict], gate: Gate, configs: list[tuple[int, int]]) -> dict:
    """Scores for every window of every conversation under each (W, O). Distinct window texts are scored once."""
    jobs = {}
    for c in convs:
        for w, o in configs:
            for a, b in gating.windows(len(c["turns"]), w, o):
                jobs.setdefault(gating.render(c["turns"][a:b]), None)
    texts = list(jobs)
    with ThreadPoolExecutor(12) as pool:
        for text, s in zip(texts, pool.map(gate.score, texts)):
            jobs[text] = s
    return jobs


def evaluate(convs: list[dict], scores: dict, w: int, o: int, t: float) -> dict:
    pos = [c for c in convs if c["health"]]
    neg = [c for c in convs if not c["health"]]
    conv_hit = turn_total = turn_hit = 0
    chars_all = chars_kept = calls = 0
    passed_neg: dict[str, int] = {}
    misses = []
    for c in convs:
        n = len(c["turns"])
        wins = gating.windows(n, w, o)
        calls += len(wins)
        ss = [scores[gating.render(c["turns"][a:b])] for a, b in wins]
        kept = gating.select(n, wins, ss, t)
        kept_ids = {c["turns"][i].id for i in kept}
        chars_all += sum(len(x.text) for x in c["turns"])
        chars_kept += sum(len(c["turns"][i].text) for i in kept)
        if c["health"]:
            conv_hit += bool(kept)
            turn_total += len(c["health"])
            hit = c["health"] & kept_ids
            turn_hit += len(hit)
            if c["health"] - kept_ids:
                misses.append({"id": c["id"], "missed": sorted(c["health"] - kept_ids), "passed": bool(kept)})
        elif kept:
            key = "distractor" if c["distractor_only"] else c["source"]
            passed_neg[key] = passed_neg.get(key, 0) + 1
    passed = conv_hit + sum(passed_neg.values())
    return {"W": w, "O": o, "T": t, "conversations": len(convs), "positives": len(pos), "negatives": len(neg),
            "conv_recall": round(conv_hit / len(pos), 4), "turn_recall": round(turn_hit / turn_total, 4),
            "precision": round(conv_hit / passed, 4) if passed else None,
            "negatives_passed": passed_neg, "negatives_passed_share": round(sum(passed_neg.values()) / len(neg), 4),
            "text_kept_share": round(chars_kept / chars_all, 4), "gate_calls": calls, "misses": misses}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tune", action="store_true")
    ap.add_argument("--test", nargs=3, metavar=("W", "O", "T"))
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    gate = Gate(run_id="gate-" + ("test" if args.test else "dev"))
    if args.tune:
        convs = load("dev")
        configs = [(w, o) for w in GRID_W for o in GRID_O if o < w]
        scores = score_all(convs, gate, configs)
        rows = [evaluate(convs, scores, w, o, t) for w, o in configs for t in GRID_T]
        ok = [r for r in rows if r["conv_recall"] >= TARGET_CONV and r["turn_recall"] >= TARGET_TURN]
        # among configs meeting both recall targets: least text kept, then fewest gate calls
        best = min(ok, key=lambda r: (r["text_kept_share"], r["gate_calls"])) if ok else None
        json.dump({"grid": rows, "chosen": best, "gate_cost_usd": round(gate.cost, 4)},
                  open(OUT / "dev_grid.json", "w"), indent=1)
        for r in sorted(rows, key=lambda r: (r["W"], r["O"], r["T"])):
            print(f"W{r['W']} O{r['O']} T{r['T']:<5} conv {r['conv_recall']:.3f} turn {r['turn_recall']:.3f} "
                  f"prec {r['precision']} kept {r['text_kept_share']:.2f} calls {r['gate_calls']}")
        print("chosen:", {k: v for k, v in (best or {}).items() if k != "misses"}, "| cost $", round(gate.cost, 4))
    if args.test:
        w, o, t = int(args.test[0]), int(args.test[1]), float(args.test[2])
        convs = load("test")
        scores = score_all(convs, gate, [(w, o)])
        r = evaluate(convs, scores, w, o, t)
        r["gate_cost_usd"] = round(gate.cost, 4)
        json.dump(r, open(OUT / "test.json", "w"), indent=1)
        print({k: v for k, v in r.items() if k != "misses"})
        print("misses:", json.dumps(r["misses"], indent=1))


if __name__ == "__main__":
    main()
