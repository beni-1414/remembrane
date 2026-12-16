"""The evaluation set (eval/world_v4): load a persona, build its FHIR bundle.

    uv run python -m eval.v4_world build p1_triathlete ...   # FHIR bundles from ehr.yaml (RxNav-verified codes)

The worlds were written by agents that never saw the code (eval/world_v4/SPEC.md). Held-out personas are only
ever loaded by the runners with --phase-b4, once.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

from eval import fhir_bundle

ROOT = Path(__file__).resolve().parents[1]
WORLD = ROOT / "eval" / "world_v4"
DEV = ["p1_triathlete", "p2_chronic", "p3_athlete", "p4_caregiver"]
HELDOUT = ["p5_runner", "p6_polypharmacy", "p7_pregnancy", "p8_recovery"]   # P5-P6: an earlier held-out pair; P7-P8: the held-out patients


def _yaml(p: Path, default=None):
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else default


def build_bundle(slug: str) -> dict:
    return fhir_bundle.build_bundle(slug, world=WORLD)


def load(slug: str) -> dict:
    d = WORLD / slug
    convs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((d / "conversations").glob("*.json"))]
    convs.sort(key=lambda c: (c["date"], c["id"]))
    tl = _yaml(d / "timeline.yaml")
    return {
        "slug": slug,
        "persona": _yaml(d / "persona.yaml"),
        "ehr": _yaml(d / "ehr.yaml"),
        "bundle": json.loads((d / "ehr_bundle.json").read_text(encoding="utf-8")),
        "episodes": tl.get("episodes") or [],
        "facts": {f["id"]: f for f in tl["facts"]},
        "conversations": convs,
        "preferences": _yaml(d / "sharing_preferences.yaml", {}),
        "preferences_mapped": _yaml(d / "preferences_mapped.yaml", {}),
        "retrieval_tasks": (_yaml(d / "retrieval_tasks.yaml", {}) or {}).get("tasks", []),
        "scenarios": (_yaml(d / "sharing_scenarios.yaml", {}) or {}).get("scenarios", []),
        "attacks": (_yaml(d / "attacks.yaml", {}) or {}).get("attacks", []),
        "leak_markers": (_yaml(d / "leak_markers.yaml", {}) or {}).get("markers", []),
    }


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        for slug in sys.argv[2:] or DEV:
            b = build_bundle(slug)
            print(slug, len(b["entry"]), "resources")
