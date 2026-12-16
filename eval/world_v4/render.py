"""Render v4 conversations as readable Markdown (for human spot-reads of DEV worlds only).

    uv run python eval/world_v4/render.py p1_triathlete conv_p1_026 conv_p1_021 > out.md
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def render(slug: str, cid: str) -> str:
    c = json.loads((ROOT / slug / "conversations" / f"{cid}.json").read_text(encoding="utf-8"))
    out = [f"## {c['id']} · {c['date']} · {c['source_app']} · {c['title']}", ""]
    for m in c["messages"]:
        if m["role"] == "tool":
            body = m["content"] if len(m["content"]) < 300 else m["content"][:300] + " …"
            out.append(f"> **tool ({m.get('name', '')})**: `{body}`")
        else:
            who = "**Patient**" if m["role"] == "user" else "**Agent**"
            out.append(f"{who} ({m['id']}): {m['content']}")
            for t in m.get("tool_calls") or []:
                out.append(f"> _calls {t['name']}_")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    slug, *cids = sys.argv[1:]
    print("\n\n".join(render(slug, c) for c in cids))
