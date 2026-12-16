"""Run the extractor on the hard corpus (cases.yaml) with one or more models.

    uv run python -m eval.ontology_agreement.run --models haiku sonnet opus [--cases C01 C05] [--run-id NAME]

Each (model, case) gets a fresh store holding the case's existing items, then one conversation through
`remembrane.extract`. Saved per case: every model round, the problems code found, and the resulting graph, under
results/ontology_agreement/<run-id>/<model>/<case>.json. Models run through headless Claude Code (no API cost).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

import yaml

from remembrane import status
from remembrane.capture import Conversation, Turn
from remembrane.extract import extract
from remembrane.llm import LLM
from remembrane.store import Store

HERE = Path(__file__).resolve().parent
OUT = Path(__file__).resolve().parents[2] / "results" / "ontology_agreement"


def load_cases() -> tuple[str, list[dict]]:
    data = yaml.safe_load((HERE / "cases.yaml").read_text(encoding="utf-8"))
    return data["person"], data["cases"]


def build(person: str, case: dict) -> tuple[Store, Conversation]:
    store = Store()
    store.add_person(person)
    for it in case["state"]:
        iid = store.add_item(person, it["kind"], it["title"], it["timescale"], body_site=it.get("body_site"),
                             side=it.get("side"), drug=it.get("drug"), item_id=it["id"])
        store.set_codes(iid, [tuple(c) for c in it.get("codes") or []])
        store.set_categories(iid, set(it.get("categories") or []), "code" if it.get("codes") else "model")
        for m in it.get("mentions") or []:
            day = str(m["date"])
            mid = store.add_mention(iid, m["state"], m["by"], "new", date=day, dose=m.get("dose"),
                                    value=m.get("value"), unit=m.get("unit"))
            store.add_evidence(mid, "mention", "clinical record" if m["by"] == "clinician" else "conversation",
                               "(existing)", said_on=day)
    day = str(case["date"])
    turns = [Turn(t[0], t[1], t[2], day) for t in case["turns"]]
    return store, Conversation(person, case["id"], turns, case.get("app"))


def snapshot(store: Store, person: str, as_of: str) -> dict:
    items = []
    for it in store.items(person):
        ms = store.mentions(it["id"])
        st = status.derive(it, ms, as_of)
        items.append({"id": it["id"], "kind": it["kind"], "title": it["title"], "body_site": it["body_site"],
                      "side": it["side"], "timescale": it["timescale"], "categories": sorted(it["categories"]),
                      "categories_by": it["categories_by"], "codes": it["codes"], "status": st.status,
                      "mentions": [{k: m[k] for k in ("state", "date", "date_text", "ongoing", "expected_end", "dose",
                                                      "value", "unit", "note", "asserted_by", "reported_source",
                                                      "joined_by")} | {"quotes": [e["quote"] for e in m["evidence"]]}
                                   for m in ms]})
    edges = [{"from": e["from_item"], "type": e["type"], "to": e["to_item"], "note": e["note"],
              "quotes": [x["quote"] for x in e["evidence"]]} for e in store.edges(person)]
    return {"items": items, "edges": edges}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["haiku"])
    ap.add_argument("--cases", nargs="*")
    ap.add_argument("--run-id", default=dt.datetime.now().strftime("%Y%m%d-%H%M"))
    args = ap.parse_args()
    person, cases = load_cases()
    cases = [c for c in cases if not args.cases or c["id"] in args.cases]
    for model in args.models:
        # "haiku" etc. run through headless Claude Code; an OpenRouter id ("anthropic/claude-haiku-5.5") runs through
        # OpenRouter with reasoning off, as production would
        backend = "openrouter" if "/" in model else "claude_cli"
        llm = LLM(backend=backend, model=model, run_id=f"ontology-{args.run_id}")
        label = model.split("/")[-1] + f"-openrouter-reasoning-{llm.reasoning}" if backend == "openrouter" else model
        out_dir = OUT / args.run_id / label
        out_dir.mkdir(parents=True, exist_ok=True)
        for case in cases:
            store, conv = build(person, case)
            try:
                record = extract(conv, store, llm)
            except Exception as e:  # noqa: BLE001 - one failing case never stops the run
                record = {"error": f"{type(e).__name__}: {e}"}
            record["graph"] = snapshot(store, person, str(case["date"]))
            (out_dir / f"{case['id']}.json").write_text(json.dumps(record, indent=1, default=str), encoding="utf-8")
            r = record.get("result") or {}
            print(f"{model} {case['id']}: items {len(r.get('items_created', []))}, mentions "
                  f"{len(r.get('mentions_written', []))}, edges {len(r.get('edges_written', []))}, "
                  f"retried {record.get('retried')}, error {record.get('error')}", flush=True)
        print(f"{model}: {llm.calls} calls, {llm.tokens_in} in / {llm.tokens_out} out, list cost ${llm.list_cost:.4f}, "
              f"billed ${llm.cost:.4f}")


if __name__ == "__main__":
    main()
