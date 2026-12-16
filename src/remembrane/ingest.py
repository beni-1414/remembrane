"""Capture of one finished conversation, end to end (docs/CAPTURE.md §1–§6): cleanup → gate → extraction → code.

Idempotent (CAPTURE §2): a conversation already captured is skipped; one that has grown is captured again for its new
messages only, with the last earlier turns as context that is never evidence again.
"""

from __future__ import annotations

from dataclasses import dataclass

from remembrane import extract as extraction
from remembrane import gate as gating
from remembrane.capture import Conversation, Turn
from remembrane.gate import Gate
from remembrane.llm import LLM


@dataclass(frozen=True)
class Params:
    """Gate parameters (set on the gate set's dev split, CAPTURE §4) and extraction budgets (§10)."""
    window: int = 4                 # fixed on the gate set's dev split (2026-11-22)
    overlap: int = 1
    threshold: float = 0.2
    context_turns: int = 2          # earlier turns shown with a grown conversation's new ones
    max_excerpt_chars: int = 24000  # ≈ 6k tokens per extraction call; longer excerpts are chunked at turn boundaries


def cleanup(raw: dict, person: str) -> Conversation:
    """CAPTURE §3: tool messages dropped, an agent's tool calls reduced to their names, agent turns shortened; each
    turn keeps its id, role and day."""
    day = (raw.get("date") or "")[:10]
    turns = []
    for i, m in enumerate(raw.get("messages") or []):
        role = m.get("role")
        if role == "tool":
            continue
        text = m.get("content") or ""
        if isinstance(text, list):     # content parts
            text = " ".join(p.get("text", "") for p in text if isinstance(p, dict))
        if role != "user":
            calls = [c.get("name") or (c.get("function") or {}).get("name") for c in m.get("tool_calls") or []]
            text = " ".join(text.split())
            if len(text) > gating.AGENT_CHARS:
                text = text[:gating.AGENT_CHARS].rsplit(" ", 1)[0] + " …"
            if calls:
                text = (text + " " if text else "") + f"[used tools: {', '.join(c for c in calls if c)}]"
            role = "assistant"
        if not text.strip():
            continue
        said = (m.get("timestamp") or day or "")[:10]
        turns.append(Turn(str(m.get("id") or f"m{i + 1}"), role, text, said))
    return Conversation(person, raw["id"], turns, raw.get("source_app"))


def _chunks(turns: list, limit: int) -> list[list]:
    out, cur, size = [], [], 0
    for t in turns:
        n = len(t) if isinstance(t, str) else len(t.text) + 40
        if cur and size + n > limit:
            out.append(cur)
            cur, size = [], 0
        cur.append(t)
        size += n
    return out + ([cur] if cur else [])


def capture(raw: dict, person: str, store, llm: LLM, gate: Gate, params: Params = Params(),
            captured_through: str | None = None, asked_about: dict[str, str] | None = None) -> dict:
    """Capture one conversation. Returns a record of what happened (gate decision, extraction records).
    `asked_about` is the check-in's (checkin.py): the person's answer (message id) -> the item its question was about."""
    conv = cleanup(raw, person)
    conv.asked_about = dict(asked_about or {})
    record = {"conversation": conv.id, "person": person, "status": None, "extractions": []}
    prev = store.conversation(person, conv.id)
    seen = prev["seen"] if prev else 0
    if seen >= len(conv.turns):
        store.log(person, conv.id, "capture.skip", reason="already captured", seen=seen)
        record["status"] = "skipped"
        return record

    decision = gating.decide(conv.turns, gate, params.window, params.overlap, params.threshold, only_from=seen)
    summary = {**decision.summary(params.threshold), "model": gate.model, "from_turn": seen}
    record["gate"] = summary
    if not decision.passed:
        store.record_conversation(person, conv.id, conv.source_app, captured_through, summary, seen=len(conv.turns))
        store.log(person, conv.id, "gate.stop", **summary)
        record["status"] = "gated_out"
        return record

    kept = decision.kept
    context = [i for i in range(max(0, seen - params.context_turns), seen) if i not in kept] if seen else []
    excerpt = gating.excerpt_text(conv.turns, sorted(set(context) | set(kept)))
    context_only = frozenset(conv.turns[i].id for i in range(seen))
    for i in kept:
        t = conv.turns[i]
        store.add_excerpt(person, conv.id, t.id, t.role, t.said_on, t.text)

    for chunk in _chunks(excerpt, params.max_excerpt_chars):
        if not any(isinstance(t, Turn) and t.role == "user" and t.id not in context_only for t in chunk):
            continue
        record["extractions"].append(extraction.extract(conv, store, llm, chunk, context_only, gate))
    # only now is the conversation marked as captured, so a failure above leaves it to be captured again
    store.record_conversation(person, conv.id, conv.source_app, captured_through, summary, seen=len(conv.turns))
    record["status"] = "captured"
    return record
