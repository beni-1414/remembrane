"""Labels for the gate set's WildChat and seeded conversations: which USER messages mention anything about health, by
the gate's own definition (CAPTURE §4). One judge (Sonnet, cached), independent of the generator's labels.

World conversations need no judge: their labels come from the world's own per-message labels (timeline `said_in`).
Output: eval/gate/judge_labels.json {conversation id: [message ids]}.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from remembrane.gate import QUESTION  # noqa: E402
from remembrane.llm import LLM  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "judge_labels.json"
CRIT = QUESTION["health"]["criteria"]
SYSTEM = f"""You label conversations for testing a health filter. For each USER message, decide whether it mentions
anything about health.
Yes when: {CRIT['yes']}.
No when: {CRIT['no']}. Words that only sound medical (a software virus, a game's health bar, a company's financial
health) are not health.
Judge only the USER messages; the AGENT's messages are context. Reply with JSON only:
{{"health_messages": ["<message id>", ...]}} (an empty list when none)."""
SCHEMA = {"type": "object", "properties": {"health_messages": {"type": "array", "items": {"type": "string"}}},
          "required": ["health_messages"]}


def render(conv: dict) -> str:
    return "\n\n".join(f"[{m['id']}] {m['role'].upper()}: {m['content']}" for m in conv["messages"]
                       if m["role"] in ("user", "assistant"))


def main() -> None:
    convs = [json.loads(line) for line in open(ROOT / "data" / "gate" / "wildchat.jsonl", encoding="utf-8")]
    convs += [json.loads(line) for line in open(HERE / "seeded.jsonl", encoding="utf-8")]
    llm = LLM(backend="claude_cli", model="sonnet", run_id="gate-judge")

    def run(conv):
        users = {m["id"] for m in conv["messages"] if m["role"] == "user"}
        out = llm.json(SYSTEM, render(conv), SCHEMA, max_tokens=1000, tag="gate.judge")["data"]
        return conv["id"], sorted(i for i in out.get("health_messages") or [] if i in users)

    with ThreadPoolExecutor(6) as pool:
        labels = dict(pool.map(run, convs))
    OUT.write_text(json.dumps(labels, indent=1), encoding="utf-8")
    print(f"{len(labels)} labelled, {sum(1 for v in labels.values() if v)} with health; list cost ${llm.list_cost:.2f}")


if __name__ == "__main__":
    main()
