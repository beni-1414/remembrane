"""Sample real conversations from WildChat-1M (allenai, ODC-BY; ungated) for the gate set.

The text is saved under data/gate/ (not committed); only conversation hashes go into the repo (eval/gate/wildchat_ids.json).
Filters: English, no toxic or redacted turn, 2-8 user turns, at most 8000 characters in all.
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "gate" / "wildchat.jsonl"
IDS = ROOT / "eval" / "gate" / "wildchat_ids.json"
API = "https://datasets-server.huggingface.co/rows"
TOTAL_ROWS = 830_000      # approximate size of the train split; offsets are drawn below it


def ok(row: dict) -> bool:
    conv = row.get("conversation") or []
    users = [t for t in conv if t.get("role") == "user"]
    return (row.get("language") == "English" and 2 <= len(users) <= 8 and not row.get("toxic") and not row.get("redacted")
            and not any(t.get("toxic") or t.get("redacted") for t in conv)
            and sum(len(t.get("content") or "") for t in conv) <= 8000)


def main(want: int = 200, seed: int = 20261121) -> None:
    rng = random.Random(seed)
    got, seen = [], set()
    while len(got) < want:
        offset = rng.randrange(0, TOTAL_ROWS)
        try:
            r = httpx.get(API, params={"dataset": "allenai/WildChat-1M", "config": "default", "split": "train",
                                       "offset": offset, "length": 100}, timeout=60)
            r.raise_for_status()
        except httpx.HTTPError as e:
            print("retry:", e, file=sys.stderr)
            time.sleep(5)
            continue
        rows = [x["row"] for x in r.json().get("rows", [])]
        cands = [x for x in rows if ok(x) and x["conversation_hash"] not in seen]
        if cands:
            x = rng.choice(cands)       # one per page, so the sample spreads over the dataset
            seen.add(x["conversation_hash"])
            got.append({"id": "wc_" + x["conversation_hash"][:16], "hash": x["conversation_hash"],
                        "messages": [{"id": f"m{i + 1}", "role": t["role"], "content": t["content"]}
                                     for i, t in enumerate(x["conversation"])]})
            print(len(got), file=sys.stderr)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(g) + "\n" for g in got), encoding="utf-8")
    IDS.write_text(json.dumps({"dataset": "allenai/WildChat-1M", "license": "ODC-BY", "seed": seed,
                               "filters": __doc__.strip().splitlines()[-1],
                               "conversation_hashes": [g["hash"] for g in got]}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
