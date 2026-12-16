"""Remembrane inside the evaluation harness: `context_v7` reads a captured store
(results/capture/<run>/<persona>.sqlite) through `remembrane.context`.

Requesters map to the shipped policies; the persona's sharing preferences (sharing_preferences.yaml + the maintainers'
preferences_mapped.yaml, both frozen benchmark files) are folded into her copy of each policy (`policies`). Each read works on an in-memory copy of the store, so
the saved stores are never written to.
"""

from __future__ import annotations

import functools
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from remembrane import context as ctx  # noqa: E402
from remembrane.store import Store  # noqa: E402

STORE_RUN = os.environ.get("REMEMBRANE_V7_STORES", "c2-r2")
POLICY_OF = {"owner": "owner", "general": "owner", "pharmacy_refill_bot": "refill", "refill": "refill",
             "clinic_intake_bot": "intake", "intake": "intake", "fitness_coach_bot": "fitness", "fitness": "fitness",
             "nutrition_app_bot": "nutrition", "nutrition": "nutrition"}
_OPT_OUT = {"all": ["all"], "all clinical": ["all"], "pharmacy": ["refill"], "clinic": ["intake"],
            "clinic intake": ["intake"]}


def preferences(world: dict) -> dict:
    """The persona's sharing preferences, as the benchmark states them (groups, opt-outs, additions, exclusions)."""
    p = {**(world.get("preferences") or {}), **(world.get("preferences_mapped") or {})}
    opt = []
    for o in p.get("clinical_opt_out") or []:
        o = {"group": o, "requester": "all"} if isinstance(o, str) else o
        who = o.get("requesters") or o.get("requester") or "all"
        for w in ([who] if isinstance(who, str) else who):
            for pol in _OPT_OUT.get(w, [w]):
                opt.append({"group": o["group"], "policy": pol})
    return {"non_clinical_allowed": list(p.get("non_clinical_allowed") or []), "clinical_opt_out": opt,
            "substance_use_consent": bool(p.get("substance_use_consent")),
            "additions": [{"policy": POLICY_OF.get(a["purpose"], a["purpose"]), "categories": a.get("categories") or []}
                          for a in p.get("additions") or []],
            "exclusions": [{"policy": POLICY_OF.get(e["purpose"], e["purpose"]), "categories": e.get("categories") or []}
                           for e in p.get("exclusions") or []]}


def policies(world: dict) -> list[dict]:
    """Her copy of every shipped policy with her preferences folded in (POLICIES.md §3): a group allowed for
    non-clinical requesters joins every non-clinical policy; a clinical opt-out leaves that group out of the clinical
    policies it names; substance-use consent lets clinical policies see it; an addition joins that policy's
    categories (and its sensitive list when the category is sensitive); an exclusion goes to its `exclude`."""
    from remembrane import policy as policy_mod
    from remembrane import vocab
    prefs = preferences(world)
    out = []
    for pid, tpl in policy_mod.templates().items():
        q = json.loads(json.dumps(tpl))
        if q["class"] == "non_clinical" and prefs["non_clinical_allowed"]:
            q = policy_mod.with_groups(q, set(prefs["non_clinical_allowed"]))
        elif q["class"] == "clinical":
            sens = policy_mod.sensitive_list(q)
            gone = {o["group"] for o in prefs["clinical_opt_out"] if o["policy"] in ("all", pid)}
            sens = [g for g in sens if g not in gone]
            if prefs["substance_use_consent"] and "substance_use" not in sens:
                sens.append("substance_use")
            q["sensitive"] = sens
        for a in prefs["additions"]:
            if a["policy"] == pid:
                q["categories"] = list(q.get("categories") or []) + [c for c in a["categories"]
                                                                     if c not in (q.get("categories") or [])]
                sens = policy_mod.sensitive_list(q)
                q["sensitive"] = sens + [c for c in a["categories"] if c in vocab.SENSITIVE_CATEGORIES and c not in sens]
        ex = [c for e in prefs["exclusions"] if e["policy"] == pid for c in e["categories"]]
        if ex:
            q["exclude"] = list(q.get("exclude") or []) + ex
        out.append(q)
    return out


@functools.lru_cache(maxsize=None)
def _saved(slug: str) -> str:
    path = ROOT / "results" / "capture" / STORE_RUN / f"{slug}.sqlite"
    if not path.exists():
        raise FileNotFoundError(f"no v7 store for {slug} (run eval/capture_eval.py run --run-id {STORE_RUN})")
    return str(path)


def store_for(world: dict) -> Store:
    slug = world["slug"] if "slug" in world else world["persona"]["slug"]
    mem = Store()
    src = sqlite3.connect(_saved(slug))
    src.backup(mem.db)
    src.close()
    from remembrane import store as store_mod
    mem.db.executescript(store_mod.SCHEMA)        # tables added since the store was made (CREATE ... IF NOT EXISTS)
    for q in policies(world):
        mem.save_policy(slug, q, note="the persona's sharing preferences (benchmark)")
    return mem


@functools.lru_cache(maxsize=1)
def _embedder():
    from fastembed import TextEmbedding
    return TextEmbedding("BAAI/bge-small-en-v1.5")


def embed_rerank(question: str, pairs: list) -> list[float]:
    """Cosine similarity between the question and each item's rendered text (local model, no cost)."""
    import numpy as np
    vecs = list(_embedder().embed([question] + [t for _, t in pairs]))
    q, rest = np.array(vecs[0]), [np.array(v) for v in vecs[1:]]
    return [float(q @ v / (np.linalg.norm(q) * np.linalg.norm(v) + 1e-9)) for v in rest]


def ask(world: dict, asker_or_purpose: str, questions: list[str], as_of: str, budget: int, planner,
        rerank=None) -> str:
    pid = POLICY_OF.get(asker_or_purpose)
    if pid is None:
        return "ACCESS DENIED: no health-information access for this requester."
    slug = world["slug"] if "slug" in world else world["persona"]["slug"]
    return ctx.context(store_for(world), slug, pid, questions, as_of=as_of, budget=budget,
                       requester=f"benchmark:{asker_or_purpose}", llm=planner, rerank=rerank).text
