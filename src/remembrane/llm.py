"""LLM client for capture and context: structured JSON replies, a disk cache, and a call log.

Backends (docs/CAPTURE.md §10):
- `claude_cli`: headless Claude Code (`claude -p`) for development. Our system prompt *replaces* Claude Code's own,
  with no tools, settings or MCP servers, so the model sees only our prompt. Billed to the subscription; its cost
  estimate (`total_cost_usd`) is logged as `list_cost_usd`.
- `openrouter`: any OpenRouter model ID.
- `openai`: any OpenAI-compatible server (a local model), at `REMEMBRANE_LLM_BASE_URL`.

Every answer is cached on disk by its logical request, so reruns and tests replay byte for byte. Every call, cached or
not, is appended to the call log (tokens and cost, no content): `results/llm_calls.jsonl` for the evaluation, which is
how it measures cost, or the file REMEMBRANE_CALL_LOG names (a running portal or server logs next to its store). Nothing here caps spending: limit the key itself at its provider. `REMEMBRANE_LLM_REPLAY=1` raises on a
cache miss instead of calling a model (tests).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import httpx

from remembrane import config


class CacheMiss(RuntimeError):
    pass


_lock = threading.Lock()
_CLI_DIR = Path(os.environ.get("REMEMBRANE_CLI_DIR", "/tmp/remembrane_claude_cli"))


def claude_bin() -> str:
    """The `claude` command: REMEMBRANE_CLAUDE_BIN, else on PATH, else the newest VS Code extension's bundled binary."""
    import glob
    import shutil
    if b := os.environ.get("REMEMBRANE_CLAUDE_BIN"):
        return b
    if b := shutil.which("claude"):
        return b
    found = sorted(glob.glob(os.path.expanduser(
        "~/.vscode-server/extensions/anthropic.claude-code-*/resources/native-binary/claude")))
    return found[-1] if found else "claude"


def parse_json(text: str) -> dict:
    """The first JSON object in a reply (models sometimes wrap it in prose or a code fence)."""
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("{"):]
    start = t.find("{")
    if start < 0:
        raise ValueError("no JSON object in the reply")
    depth = 0
    for i, ch in enumerate(t[start:], start):
        depth += ch == "{"
        depth -= ch == "}"
        if depth == 0:
            return json.loads(t[start:i + 1])
    raise ValueError("unterminated JSON object")


class LLM:
    def __init__(self, backend: str | None = None, model: str | None = None, run_id: str | None = None,
                 use_cache: bool = True, cache_dir: Path = config.LLM_CACHE_DIR):
        self.backend = backend or config.env("REMEMBRANE_LLM_BACKEND", "openrouter")
        default = {"claude_cli": "haiku", "openrouter": "anthropic/claude-haiku-5.5", "openai": "local"}[self.backend]
        self.model = model or config.env("REMEMBRANE_LLM_MODEL", default)
        self.run_id = run_id
        self.use_cache = use_cache
        self.cache_dir = Path(cache_dir)
        self.replay_only = config.env("REMEMBRANE_LLM_REPLAY") == "1"
        self.reasoning = config.env("REMEMBRANE_LLM_REASONING", "low")     # openrouter backend only (CAPTURE §10)
        self.calls = self.tokens_in = self.tokens_out = 0
        self.cost = self.list_cost = 0.0

    def json(self, system: str, user: str, schema: dict | None = None, *, max_tokens: int = 4000, tag: str = "") -> dict:
        """One structured call. Returns {"data": <parsed JSON>, "usage": {...}, "cached": bool}."""
        request = {"backend": self.backend, "model": self.model, "system": system, "user": user, "schema": schema,
                   "max_tokens": max_tokens}
        if self.backend == "openrouter":
            request["reasoning"] = self.reasoning
        key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        cf = self.cache_dir / key[:2] / f"{key}.json"
        if self.use_cache and cf.exists():
            saved = json.loads(cf.read_text(encoding="utf-8"))
            self._log(tag, key, saved["usage"], cached=True, latency=0.0)
            return {"data": saved["data"], "usage": saved["usage"], "cached": True}
        if self.replay_only:
            raise CacheMiss(f"LLM cache miss in replay-only mode (tag={tag!r}, key={key[:12]})")
        t0 = time.time()
        if self.backend == "claude_cli":
            data, usage = self._cli(system, user, schema)
        else:
            data, usage = self._chat(system, user, schema, max_tokens)
        latency = time.time() - t0
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps({"data": data, "usage": usage}, sort_keys=True, indent=1), encoding="utf-8")
        self._log(tag, key, usage, cached=False, latency=latency)
        return {"data": data, "usage": usage, "cached": False}

    # --- backends ------------------------------------------------------------------------------------------------
    def _cli(self, system: str, user: str, schema: dict | None) -> tuple[dict, dict]:
        _CLI_DIR.mkdir(parents=True, exist_ok=True)
        cmd = [claude_bin(), "-p", "--model", self.model, "--output-format", "json", "--system-prompt", system or " ",
               "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]
        if schema:
            cmd += ["--json-schema", json.dumps(schema)]
        last = ""
        for wait in (5, 30, 60, 120, 300, 600):
            try:
                proc = subprocess.run(cmd, input=user, capture_output=True, text=True, encoding="utf-8", timeout=600,
                                      cwd=_CLI_DIR)
                raw = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
                if proc.returncode == 0 and not raw.get("is_error"):
                    data = raw.get("structured_output")
                    if data is None:
                        data = parse_json(raw.get("result") or "")
                    u = raw.get("usage") or {}
                    usage = {"prompt_tokens": int(u.get("input_tokens") or 0)
                             + int(u.get("cache_creation_input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0),
                             "completion_tokens": int(u.get("output_tokens") or 0),
                             "cache_read_tokens": int(u.get("cache_read_input_tokens") or 0),
                             "cost": 0.0, "list_cost_usd": raw.get("total_cost_usd")}
                    return data, usage
                last = f"rc={proc.returncode} {str(raw.get('result') or proc.stderr or proc.stdout)[:300]}"
            except (subprocess.TimeoutExpired, ValueError) as e:
                last = f"{type(e).__name__}: {e}"
            time.sleep(wait)
        raise RuntimeError(f"claude -p failed: {last}")

    def _chat(self, system: str, user: str, schema: dict | None, max_tokens: int) -> tuple[dict, dict]:
        if self.backend == "openrouter":
            base, key = config.OPENROUTER_BASE, config.env("OPENROUTER_API_KEY")
            if not key:
                raise RuntimeError("OPENROUTER_API_KEY is not set in the environment")
        else:
            base, key = config.env("REMEMBRANE_LLM_BASE_URL", "http://localhost:11434/v1"), config.env("REMEMBRANE_LLM_KEY", "none")
        if self.backend == "openrouter" and self.reasoning != "off":
            max_tokens += 12000      # reasoning tokens count against the output limit; the reply still needs its own room
        body = {"model": self.model, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if schema and self.backend == "openrouter" and self.model.startswith("anthropic/"):
            # Anthropic rejects large strict schemas ("too many optional parameters"); the schema goes in the prompt and
            # code validates the reply tolerantly (CAPTURE §6.1)
            body["messages"][0]["content"] = (system + "\n\nReply with one JSON object matching this JSON Schema:\n"
                                              + json.dumps(schema))
        elif schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}}
        if self.backend == "openrouter":
            body["usage"] = {"include": True}
            # off by default, as in the earlier experiments; REMEMBRANE_LLM_REASONING=low|medium|high turns it on
            body["reasoning"] = {"enabled": False} if self.reasoning == "off" else {"effort": self.reasoning}
            if self.model.startswith("anthropic/"):
                body["provider"] = {"order": ["Anthropic"], "allow_fallbacks": False}
        last = ""
        for attempt in range(4):
            try:
                r = httpx.post(f"{base}/chat/completions", json=body, timeout=180,
                               headers={"Authorization": f"Bearer {key}", "X-Title": "remembrane"})
                out = r.json()
                if r.status_code == 200 and out.get("choices"):
                    text = out["choices"][0]["message"].get("content") or ""
                    u = out.get("usage") or {}
                    return parse_json(text), {"prompt_tokens": u.get("prompt_tokens") or 0,
                                              "completion_tokens": u.get("completion_tokens") or 0,
                                              "cache_read_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
                                              "cost": float(u.get("cost") or 0.0)}
                last = f"HTTP {r.status_code}: {json.dumps(out.get('error', out))[:300]}"
                if r.status_code in (400, 401, 402, 403, 404):
                    break
            except (httpx.HTTPError, ValueError) as e:
                last = f"{type(e).__name__}: {e}"
            time.sleep(2 ** (attempt + 1))
        raise RuntimeError(f"LLM call failed: {last}")

    def _log(self, tag: str, key: str, usage: dict, *, cached: bool, latency: float) -> None:
        self.calls += 1
        self.tokens_in += int(usage.get("prompt_tokens") or 0)
        self.tokens_out += int(usage.get("completion_tokens") or 0)
        if not cached:
            self.cost += float(usage.get("cost") or 0.0)
            self.list_cost += float(usage.get("list_cost_usd") or 0.0)
        row = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "run_id": self.run_id, "tag": tag,
               "backend": self.backend, "model": self.model, "key": key[:16],
               "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
               "cache_read_tokens": usage.get("cache_read_tokens"), "cost": 0.0 if cached else usage.get("cost", 0.0),
               "list_cost_usd": None if cached else usage.get("list_cost_usd"), "cached": cached,
               "latency_s": round(latency, 3)}
        path = Path(config.env("REMEMBRANE_LLM_LOG") or config.call_log()) if cached else config.call_log()
        path.parent.mkdir(parents=True, exist_ok=True)
        with _lock, open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
