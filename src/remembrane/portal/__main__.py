"""Run Remembrane: the welcome site, the portal, /for-agents.md and the agent API (under /api), in one process on one
store. `--demo` serves Natalie's demo account; `--reset` rebuilds it from its source first.

    python -m remembrane.portal --demo --reset                        # the demo, on http://127.0.0.1:8790
    python -m remembrane.portal --db data/remembrane.sqlite           # a real store
    python -m remembrane.portal --host 0.0.0.0 --public-url https://remembrane.example.org   # reachable by others

Settings and the model key are read from the environment, and from a `.env` file in the current folder or the
repository root (variables already set win). OPENROUTER_API_KEY is needed for the Record Keeper's check-in and for
capture. Every option can also be set in the environment (REMEMBRANE_HOST, REMEMBRANE_PORT, REMEMBRANE_DB, REMEMBRANE_DEMO=1,
REMEMBRANE_RESET=1, REMEMBRANE_PUBLIC_URL, REMEMBRANE_TODAY), which is how the Docker image is configured.
REMEMBRANE_STATE_DIR puts the default stores in one folder (demo.sqlite and remembrane.sqlite, kept apart).
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import uvicorn

from remembrane import config
from remembrane.portal import demo
from remembrane.portal.app import build
from remembrane.store import Store


def main() -> None:
    config.load_dotenv(Path.cwd() / ".env", config.ROOT / ".env")
    env = os.environ.get
    on = lambda name: env(name, "") in ("1", "true", "yes")   # noqa: E731
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--demo", action="store_true", default=on("REMEMBRANE_DEMO"),
                    help="serve Natalie's demo account (built on first run)")
    ap.add_argument("--reset", action="store_true", default=on("REMEMBRANE_RESET"),
                    help="with --demo: rebuild the demo store from its source, discarding every change made since")
    ap.add_argument("--db", default=env("REMEMBRANE_DB"),
                    help="the store (default: demo.sqlite with --demo, else remembrane.sqlite, in REMEMBRANE_STATE_DIR; "
                         "without it, data/portal/demo.sqlite and data/remembrane.sqlite)")
    ap.add_argument("--today", default=env("REMEMBRANE_TODAY"), help="the portal's today (ISO day); default: the real date")
    ap.add_argument("--host", default=env("REMEMBRANE_HOST", "127.0.0.1"),
                    help="0.0.0.0 to accept connections from other machines (default: this machine only)")
    ap.add_argument("--port", type=int, default=int(env("REMEMBRANE_PORT", "8790")))
    ap.add_argument("--public-url", default=env("REMEMBRANE_PUBLIC_URL"),
                    help="the address people and agents use, if not the one they connect to (e.g. behind a proxy)")
    a = ap.parse_args()
    state = env("REMEMBRANE_STATE_DIR")
    default = (Path(state) / ("demo.sqlite" if a.demo else "remembrane.sqlite") if state
               else demo.DEMO_DB if a.demo else Path("data/remembrane.sqlite"))
    path = Path(a.db or default)
    path.parent.mkdir(parents=True, exist_ok=True)
    # model calls made while serving are logged next to the store (git-ignored locally, on the volume in Docker),
    # never in the evaluation's record results/llm_calls.jsonl
    os.environ.setdefault("REMEMBRANE_CALL_LOG", str(path.parent / "llm_calls.jsonl"))
    url = (a.public_url or f"http://{'127.0.0.1' if a.host in ('0.0.0.0', '::') else a.host}:{a.port}").rstrip("/")
    if a.demo and (a.reset or not path.exists()):
        info = demo.seed(path)
        print(f"demo store rebuilt at {path}; one-time approval link: {url}{info['approval_link']}", flush=True)
    print(f"Remembrane at {url}  (portal: /signin · agents: /for-agents.md · API: /api)", flush=True)
    if a.demo:
        print(f"demo sign-in: {demo.EMAIL} / {demo.PASSWORD}", flush=True)
    if env("REMEMBRANE_LLM_BACKEND", "openrouter") == "openrouter" and not env("OPENROUTER_API_KEY"):
        print("WARNING: OPENROUTER_API_KEY is not set, so the Record Keeper can't save a check-in and capture is off. "
              "Put OPENROUTER_API_KEY=... in a .env file here (or export it) and restart.", flush=True)
    else:
        print("model key: found", flush=True)
    uvicorn.run(build(Store(path), today=a.today, demo=a.demo, public_url=a.public_url), host=a.host, port=a.port,
                log_level="warning", proxy_headers=True, forwarded_allow_ips=env("FORWARDED_ALLOW_IPS", "127.0.0.1"))


if __name__ == "__main__":
    main()
