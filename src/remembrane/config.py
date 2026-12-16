"""Paths and settings. Secrets are read from the environment only when needed, never logged or written."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
RXNAV_CACHE_DIR = DATA_DIR / "rxnav_cache"      # RxNav answers cached on disk (the tests use tests/fixtures)
LLM_CACHE_DIR = DATA_DIR / "llm_cache_v7"
GATE_CACHE_DIR = DATA_DIR / "gate_cache"
RESULTS_DIR = ROOT / "results"
LLM_CALL_LOG = RESULTS_DIR / "llm_calls.jsonl"

OPENROUTER_BASE = "https://openrouter.ai/api/v1"
DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"   # System One decision models (JEV) through OpenRouter


def env(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)


def call_log() -> Path:
    """Where model calls are logged (tokens and cost, never content). By default the evaluation's record,
    results/llm_calls.jsonl; a running portal or API server sets REMEMBRANE_CALL_LOG to a file next to its store, so
    serving people never adds to the evaluation's record."""
    return Path(env("REMEMBRANE_CALL_LOG") or LLM_CALL_LOG)


def load_dotenv(*paths: Path) -> list[str]:
    """Set variables from `.env` files (KEY=value lines; # comments; optional quotes and `export`), never overriding
    one already in the environment. Returns the names set, never the values."""
    found = []
    for path in paths:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.removeprefix("export ").split("=", 1)
            key, value = key.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            if key and key not in os.environ:
                os.environ[key] = value
                found.append(key)
    return found
