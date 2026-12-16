"""Stage 1, the gate (docs/CAPTURE.md §4): a decision model scores overlapping windows of the cleaned conversation;
only windows that might mention health go on to extraction.

The client speaks the System One request shape (a state and typed questions in, probabilities out). Providers:
- JEV through OpenRouter's decisions endpoint (default; `config.DECISIONS_URL`, the OpenRouter key);
- any System One server, such as a self-hosted Kev (`REMEMBRANE_GATE_URL`, e.g. http://localhost:8000/v1/systemone).

Scores are cached on disk by request, and every call is appended to the same call log as the LLM calls.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from remembrane import config
from remembrane.capture import Turn
from remembrane.llm import CacheMiss

QUESTION = {
    "health": {
        "type": "noul",
        "instructions": "Does this part of a conversation mention anything about health?",
        "criteria": {
            "yes": ("the person's own body, symptoms, illness, injuries, medications, diagnoses, tests or measurements, "
                    "sleep, food or drink that affected them, exercise strain, mood or stress, care received; also "
                    "anyone else's health, and health topics in general"),
            "no": "nothing in it touches health",
        },
    }
}
AGENT_CHARS = 300        # CAPTURE §3: agent turns are shortened for the gate and for extraction context
_lock = threading.Lock()


class Gate:
    def __init__(self, url: str | None = None, model: str | None = None, use_cache: bool = True,
                 cache_dir: Path = config.GATE_CACHE_DIR, run_id: str | None = None):
        self.url = url or config.env("REMEMBRANE_GATE_URL") or config.DECISIONS_URL
        self.model = model or config.env("REMEMBRANE_GATE_MODEL", "typesafe/jev-1.14")
        self.use_cache = use_cache
        self.cache_dir = Path(cache_dir)
        self.run_id = run_id
        self.replay_only = config.env("REMEMBRANE_LLM_REPLAY") == "1"
        self.calls = self.tokens_in = 0
        self.cost = 0.0

    def score(self, state: str) -> float:
        """The probability that this window mentions anything about health."""
        return self.ask(state, QUESTION)["health"]

    def ask(self, state: str, questions: dict) -> dict[str, float]:
        """Yes-probabilities for typed yes/no questions about one state (System One `noul` questions)."""
        request = {"model": self.model, "state": state, "questions": questions}
        key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        cf = self.cache_dir / key[:2] / f"{key}.json"
        if self.use_cache and cf.exists():
            saved = json.loads(cf.read_text(encoding="utf-8"))
            self._log(key, saved["usage"], cached=True, latency=0.0)
            return saved["answers"] if "answers" in saved else {"health": float(saved["p"])}
        if self.replay_only:
            raise CacheMiss(f"gate cache miss in replay-only mode (key={key[:12]})")
        t0 = time.time()
        body = self._post(request)
        answers = {k: float(v["noul"]) for k, v in body["answers"].items()}
        usage = body.get("usage") or {}
        cf.parent.mkdir(parents=True, exist_ok=True)
        saved = {"answers": answers, "usage": usage, "model": body.get("model")}
        if set(answers) == {"health"}:
            saved["p"] = answers["health"]            # the gate's older cache format, kept for replays
        cf.write_text(json.dumps(saved, indent=1), encoding="utf-8")
        self._log(key, usage, cached=False, latency=time.time() - t0)
        return answers

    def _post(self, request: dict) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.url == config.DECISIONS_URL or "openrouter.ai" in self.url:
            key = config.env("OPENROUTER_API_KEY")
            if not key:
                raise RuntimeError("OPENROUTER_API_KEY is not set (needed for the hosted gate)")
            headers["Authorization"] = f"Bearer {key}"
        elif k := config.env("REMEMBRANE_GATE_KEY"):
            headers["Authorization"] = f"Bearer {k}"
        last = None
        for wait in (2, 5, 15, 30, 60):
            try:
                r = httpx.post(self.url, json=request, headers=headers, timeout=60)
                if r.status_code == 200:
                    return r.json()
                last = f"HTTP {r.status_code}: {r.text[:200]}"
                if r.status_code < 500 and r.status_code != 429:
                    break
            except httpx.HTTPError as e:
                last = repr(e)
            time.sleep(wait)
        raise RuntimeError(f"gate call failed: {last}")

    def _log(self, key: str, usage: dict, cached: bool, latency: float) -> None:
        self.calls += 1
        self.tokens_in += int(usage.get("input_tokens") or 0)
        if not cached:
            self.cost += float(usage.get("cost") or 0.0)
        row = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "run_id": self.run_id,
               "tag": "gate", "backend": "systemone", "model": self.model, "key": key[:16],
               "prompt_tokens": usage.get("input_tokens"), "completion_tokens": usage.get("output_tokens"),
               "cost": 0.0 if cached else usage.get("cost", 0.0), "cached": cached, "latency_s": round(latency, 3)}
        path = Path(config.env("REMEMBRANE_LLM_LOG") or config.call_log()) if cached else config.call_log()
        path.parent.mkdir(parents=True, exist_ok=True)
        with _lock, open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


# --- windows and selection (pure functions) ---------------------------------------------------------------------
def render(turns: list[Turn]) -> str:
    """A window as the gate sees it: one line per turn, agent turns shortened."""
    out = []
    for t in turns:
        text = " ".join(t.text.split())
        if t.role != "user" and len(text) > AGENT_CHARS:
            text = text[:AGENT_CHARS].rsplit(" ", 1)[0] + " …"
        out.append(f"{'USER' if t.role == 'user' else 'AGENT'}: {text}")
    return "\n".join(out)


def windows(n: int, size: int, overlap: int) -> list[tuple[int, int]]:
    """Half-open [start, end) turn ranges of `size` turns, each overlapping the previous by `overlap`. A conversation
    of `size` turns or fewer is one window; the last window ends at the last turn."""
    if size <= overlap:
        raise ValueError("the window must be longer than the overlap")
    if n <= size:
        return [(0, n)] if n else []
    step = size - overlap
    out = [(s, s + size) for s in range(0, n - size + 1, step)]
    if out[-1][1] < n:
        out.append((n - size, n))
    return out


@dataclass
class Decision:
    windows: list[tuple[int, int]]
    scores: list[float]
    kept: list[int] = field(default_factory=list)      # turn indices in the excerpt, in order

    @property
    def passed(self) -> bool:
        return bool(self.kept)

    def summary(self, threshold: float) -> dict:
        return {"windows": [list(w) for w in self.windows], "scores": [round(s, 4) for s in self.scores],
                "threshold": threshold, "kept": len(self.kept)}


def select(n: int, wins: list[tuple[int, int]], scores: list[float], threshold: float, pad: int = 1) -> list[int]:
    """CAPTURE §4: the union of the windows at or above the threshold, plus `pad` turns either side."""
    keep: set[int] = set()
    for (a, b), s in zip(wins, scores):
        if s >= threshold:
            keep.update(range(max(0, a - pad), min(n, b + pad)))
    return sorted(keep)


def decide(turns: list[Turn], gate: Gate, size: int, overlap: int, threshold: float,
           only_from: int = 0) -> Decision:
    """Score the windows and select the excerpt. `only_from`: for a conversation that has grown, only windows that
    reach a new turn (index ≥ only_from) are scored, and only new turns are kept."""
    wins = [w for w in windows(len(turns), size, overlap) if w[1] > only_from]
    scores = [gate.score(render(turns[a:b])) for a, b in wins]
    kept = [i for i in select(len(turns), wins, scores, threshold) if i >= only_from]
    return Decision(wins, scores, kept)


def excerpt_text(turns: list[Turn], kept: list[int]) -> list[Turn | str]:
    """The kept turns in order, with a marker for each omitted stretch ("[turns m14–m31 omitted]")."""
    out: list[Turn | str] = []
    prev = -1
    for i in kept:
        if i > prev + 1:
            a, b = turns[prev + 1].id, turns[i - 1].id
            out.append(f"[turn {a} omitted]" if a == b else f"[turns {a}–{b} omitted]")
        out.append(turns[i])
        prev = i
    if kept and kept[-1] < len(turns) - 1:
        a, b = turns[kept[-1] + 1].id, turns[-1].id
        out.append(f"[turn {a} omitted]" if a == b else f"[turns {a}–{b} omitted]")
    return out
