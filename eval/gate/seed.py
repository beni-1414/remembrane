"""Synthetic conversations for the gate set: ~100 seeded positives (a health remark buried in a
conversation about something else) and ~30 tricky negatives (health-sounding words, nothing about health).

Written by a model (Sonnet through the cached LLM client, so reruns replay). Output: eval/gate/seeded.jsonl (ours to
commit). Each conversation carries the generator's own label: which user messages mention health.
"""

from __future__ import annotations

import itertools
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from remembrane.llm import LLM  # noqa: E402

OUT = Path(__file__).resolve().parent / "seeded.jsonl"

APPS = ["calendar assistant", "coding assistant", "travel planner", "recipe and cooking assistant", "email drafting",
        "shopping assistant", "personal finance helper", "homework tutor", "home repair advice", "work agent",
        "language tutor", "general assistant"]
MENTIONS = [
    "a symptom of their own (pain, rash, cough, dizziness...)", "a medication they take, start, skip or stop",
    "a diagnosis they have or were just given", "a test result or measurement (blood pressure, a lab number, weight)",
    "how they slept", "their mood, anxiety or stress", "a food or drink that made them ill or that they react to",
    "an exercise strain or injury", "a family member's or friend's illness, medication or injury",
    "a general health question unrelated to themselves (a vitamin, a vaccine, a diet claim)",
    "a doctor, dentist, therapist or physio appointment", "pregnancy, contraception or sexual health",
]
STYLES = ["explicit, one clear sentence", "in passing, half a sentence inside a message about something else",
          "oblique, without medical words (\"the thing at the clinic\", \"my back's acting up again\")"]
POSITIONS = ["early", "in the middle", "near the end"]
NEGATIVE_THEMES = [
    "software: a virus scanner, a memory leak, killing a process, a health-check endpoint, a crash dump",
    "a video game: health bars, healing potions, a 'medic' class, respawning after dying",
    "business: the financial health of a company, a cash-flow injection, a hiring freeze 'surgery'",
    "words that sound medical: a fever-pitch match, cold brew, a heart-shaped cake, Dr Pepper, 'patient' as an adjective",
    "household and garden: a plant's yellowing leaves, a dead car battery, a sick-looking lawn, bleeding radiators",
    "writing and editing: the 'body' of an email, the 'heart' of an argument, cutting dead weight from a draft",
]
GEN_SYSTEM = """You write realistic test conversations between a person (USER) and an AI agent, for testing a filter
that must notice anything about health. Write like real people type: casual, sometimes lowercase, short user messages,
longer agent replies. Never mention that this is a test. Reply with one JSON object only:
{"conversations": [{"title": "...", "source_app": "...", "messages": [{"role": "user"|"assistant", "content": "..."}],
"health_messages": [<1-based positions in "messages" of the USER messages that mention anything about health>]}]}"""


def positive_specs(n: int, rng: random.Random) -> list[dict]:
    grid = list(itertools.product(APPS, MENTIONS))
    rng.shuffle(grid)
    return [{"app": a, "mention": m, "style": rng.choice(STYLES), "position": rng.choice(POSITIONS),
             "turns": rng.choice([8, 10, 12, 14, 16])} for a, m in grid[:n]]


def positive_prompt(specs: list[dict]) -> str:
    lines = [f"{i + 1}. App: {s['app']}. {s['turns']} messages in all. The conversation is about the app's task; "
             f"in exactly one USER message, {s['position']}, the person mentions {s['mention']}, {s['style']}. "
             f"Nothing else in the conversation is about health." for i, s in enumerate(specs)]
    return "Write these conversations:\n" + "\n".join(lines)


def negative_prompt(theme: str, k: int) -> str:
    return (f"Write {k} conversations, each 8-14 messages, with different apps, about: {theme}. They use words that "
            f"sound medical, but nothing in them is about anyone's health, body, mood, stress, sleep or food reactions. "
            f"health_messages is [] for every one.")


def main() -> None:
    rng = random.Random(20261121)
    llm = LLM(backend="claude_cli", model="sonnet", run_id="gate-seed")
    specs = positive_specs(100, rng)
    jobs = [("pos", positive_prompt(specs[i:i + 5])) for i in range(0, 100, 5)]
    jobs += [("neg", negative_prompt(t, 5)) for t in NEGATIVE_THEMES]

    def run(job):
        kind, prompt = job
        out = llm.json(GEN_SYSTEM, prompt, None, max_tokens=16000, tag=f"gate.seed.{kind}")["data"]
        return kind, out.get("conversations") or []

    rows = []
    with ThreadPoolExecutor(6) as pool:
        for b, (kind, convs) in enumerate(pool.map(run, jobs)):
            for j, c in enumerate(convs):
                msgs = [{"id": f"m{i + 1}", "role": m["role"], "content": m["content"]}
                        for i, m in enumerate(c.get("messages") or [])]
                health = [f"m{p}" for p in (c.get("health_messages") or [])
                          if isinstance(p, int) and 0 < p <= len(msgs) and msgs[p - 1]["role"] == "user"]
                rows.append({"id": f"seed_{kind}_{b:02d}_{j}", "kind": kind, "title": c.get("title"),
                             "source_app": c.get("source_app"), "messages": msgs, "generator_health": health})
    OUT.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(rows)} conversations; list cost ${llm.list_cost:.2f}")


if __name__ == "__main__":
    main()
