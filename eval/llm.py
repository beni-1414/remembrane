"""The evaluation's LLM client (moved here from the previous design's package, unchanged: same requests, same
cache keys, same cache in data/llm_cache, so earlier runs replay exactly).

OpenRouter chat client: pinned provider, disk cache, cost ledger and kill switch.

- Every request is pinned to `config.PROVIDER` with fallbacks off. `temperature`/`seed` are
  sent only if the pinned endpoint supports them.
- Responses are cached on disk keyed by (request body hash, model, provider). A cached
  answer costs nothing and is byte-identical, which is what makes tests and dev re-runs
  reproducible. `use_cache=False` bypasses the cache (held-out repeats) but still writes it.
- Every call, cached or not, is appended to results/llm_calls.jsonl with usage and cost.
  New network calls are refused once the ledger reaches config.KILL_SWITCH.
- Anthropic models get a prompt-cache breakpoint on the system message (covers tools + system,
  which repeat across a tool loop). It is added to the sent body only, so the disk-cache key
  is the logical request and recorded responses still replay.
- Replay-only mode (`REMEMBRANE_LLM_REPLAY=1`, set by the test suite) raises on a cache
  miss instead of spending money.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import os
import threading
import time
from pathlib import Path

import httpx


class config:  # noqa: N801 - the settings this client has always used, unchanged, so cache keys match
    ROOT = Path(__file__).resolve().parents[1]
    LLM_CACHE_DIR = ROOT / "data" / "llm_cache"
    LLM_CALL_LOG = ROOT / "results" / "llm_calls.jsonl"
    OPENROUTER_BASE = "https://openrouter.ai/api/v1"
    MODEL = os.environ.get("REMEMBRANE_MODEL", "anthropic/claude-haiku-5.5")
    PROVIDER_NAME = os.environ.get("REMEMBRANE_PROVIDER", "Anthropic")
    PROVIDER = {"order": [PROVIDER_NAME], "allow_fallbacks": False, "require_parameters": True}
    REASONING = {"enabled": False}
    SEED = 1234
    SAMPLING = {"temperature": 0, "seed": SEED}   # sent only when the pinned endpoint supports them
    KILL_SWITCH = 5.25
    LLM_BACKEND = os.environ.get("REMEMBRANE_LLM_BACKEND", "openrouter")
    CLI_MODEL = os.environ.get("REMEMBRANE_CLI_MODEL", "haiku")

    @staticmethod
    def openrouter_key() -> str:
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is not set. Export it in the environment; Remembrane never "
                               "reads a .env file.")
        return key



class BudgetExceeded(RuntimeError):
    pass


class CacheMiss(RuntimeError):
    pass


_ledger_lock = threading.Lock()
_supported: dict[tuple[str, str], set[str]] = {}


def ledger_total(log_path: Path = config.LLM_CALL_LOG) -> float:
    if not log_path.exists():
        return 0.0
    total = 0.0
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            total += float(json.loads(line).get("cost") or 0.0)
    return total


def supported_params(model: str, provider: str) -> set[str]:
    key = (model, provider)
    if key not in _supported:
        try:
            r = httpx.get(f"{config.OPENROUTER_BASE}/models/{model}/endpoints", timeout=30)
            r.raise_for_status()
            eps = [e for e in r.json()["data"]["endpoints"] if e["provider_name"] == provider]
            _supported[key] = set(eps[0].get("supported_parameters", [])) if eps else set()
        except (httpx.HTTPError, KeyError, ValueError):
            _supported[key] = set()
    return _supported[key]


class LLM:
    def __init__(self, model: str | None = None, provider: str | None = None,
                 cache_dir: Path = config.LLM_CACHE_DIR, use_cache: bool = True,
                 log_path: Path | None = None, run_id: str | None = None, backend: str | None = None):
        self.backend = backend or config.LLM_BACKEND
        if self.backend == "claude_cli":
            self.model = model or config.CLI_MODEL
            self.provider = provider or "claude_cli"
        else:
            self.model = model or config.MODEL
            self.provider = provider or config.PROVIDER_NAME
        self.cache_dir = Path(cache_dir)
        self.use_cache = use_cache
        # The test suite points the log elsewhere so replayed calls don't touch the ledger.
        self.log_path = Path(log_path or os.environ.get("REMEMBRANE_LLM_LOG") or config.LLM_CALL_LOG)
        self.run_id = run_id
        self.replay_only = os.environ.get("REMEMBRANE_LLM_REPLAY") == "1"
        self.spent = 0.0      # paid cost of calls made through this instance
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0

    # --- request building -----------------------------------------------------------------
    def _body(self, messages, tools, tool_choice, response_format, max_tokens) -> dict:
        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "provider": {"order": [self.provider], "allow_fallbacks": False, "require_parameters": True},
            "reasoning": config.REASONING,
            "usage": {"include": True},
        }
        if tools:
            body["tools"] = tools
        if tool_choice:
            body["tool_choice"] = tool_choice
        if response_format:
            body["response_format"] = response_format
        return body

    def _key(self, body: dict) -> str:
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

    def _cache_file(self, key: str) -> Path:
        return self.cache_dir / key[:2] / f"{key}.json"

    # --- main entry -----------------------------------------------------------------------
    def chat(self, messages: list[dict], *, tools: list[dict] | None = None, tool_choice=None,
             response_format: dict | None = None, max_tokens: int = 1024, tag: str = "") -> dict:
        """Returns {"message": <assistant message dict>, "usage": {...}, "cost": float,
        "cached": bool, "latency_s": float}."""
        if self.backend == "claude_cli":
            return self._chat_cli(messages, tools, response_format, max_tokens, tag)
        body = self._body(messages, tools, tool_choice, response_format, max_tokens)
        key = self._key(body)
        cf = self._cache_file(key)
        if self.use_cache and cf.exists():
            data = json.loads(cf.read_text(encoding="utf-8"))
            self._log(tag, key, data.get("usage") or {}, 0.0, True, 0.0)
            return {"message": data["choices"][0]["message"], "usage": data.get("usage") or {},
                    "cost": 0.0, "cached": True, "latency_s": 0.0}
        if self.replay_only:
            raise CacheMiss(f"LLM cache miss in replay-only mode (tag={tag!r}, key={key[:12]})")
        with _ledger_lock:
            spent = ledger_total(config.LLM_CALL_LOG)
            if spent >= config.KILL_SWITCH:
                raise BudgetExceeded(f"ledger at ${spent:.4f} >= kill switch ${config.KILL_SWITCH}")

        sent = dict(body)
        sup = supported_params(self.model, self.provider)
        for k, v in config.SAMPLING.items():
            if k in sup:
                sent[k] = v
        if self.model.startswith("anthropic/"):
            sent["messages"] = _with_cache_breakpoint(sent["messages"])
        data, latency = self._post(sent)
        usage = data.get("usage") or {}
        cost = float(usage.get("cost") or 0.0)
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps(data, sort_keys=True, indent=1), encoding="utf-8")
        self._log(tag, key, usage, cost, False, latency)
        return {"message": data["choices"][0]["message"], "usage": usage, "cost": cost,
                "cached": False, "latency_s": latency}

    # --- claude_cli backend ----------------------------------------------------------------
    def _chat_cli(self, messages, tools, response_format, max_tokens, tag) -> dict:
        """Same contract as the OpenRouter path, served by headless Claude Code.

        Tool calling is emulated: the tools are described in the system prompt and the reply is
        forced (via --json-schema) into {"content", "tool_calls"}, then converted to the OpenAI
        message shape the agent loop expects. Cost is $0 to the API ledger (subscription)."""
        system = "\n\n".join(m["content"] for m in messages if m.get("role") == "system" and isinstance(m.get("content"), str))
        convo = [m for m in messages if m.get("role") != "system"]
        schema = None
        if tools:
            system += "\n\n" + _CLI_TOOL_PREAMBLE + "\n".join(
                json.dumps({"name": t["function"]["name"], "description": t["function"].get("description", ""),
                            "parameters": t["function"].get("parameters", {})}) for t in tools)
            schema = _CLI_TOOL_SCHEMA
        elif response_format and response_format.get("type") == "json_schema":
            schema = response_format["json_schema"]["schema"]
        elif response_format:
            system += "\n\nReply with a single JSON object only."
        prompt = _flatten(convo)
        body = {"backend": "claude_cli", "model": self.model, "system": system, "prompt": prompt,
                "schema": schema, "max_tokens": max_tokens}
        key = self._key(body)
        cf = self._cache_file(key)
        if self.use_cache and cf.exists():
            data = json.loads(cf.read_text(encoding="utf-8"))
            self._log(tag, key, data.get("usage") or {}, 0.0, True, 0.0)
            return {"message": data["message"], "usage": data.get("usage") or {}, "cost": 0.0, "cached": True,
                    "latency_s": 0.0}
        if self.replay_only:
            raise CacheMiss(f"LLM cache miss in replay-only mode (tag={tag!r}, key={key[:12]})")
        raw, latency = _run_claude(self.model, system, prompt, schema)
        message = _cli_message(raw, bool(tools), schema)
        u = raw.get("usage") or {}
        usage = {"prompt_tokens": int(u.get("input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
                 + int(u.get("cache_read_input_tokens") or 0),
                 "completion_tokens": int(u.get("output_tokens") or 0),
                 "prompt_tokens_details": {"cached_tokens": int(u.get("cache_read_input_tokens") or 0)},
                 "list_cost_usd": raw.get("total_cost_usd"),
                 "served_model": ",".join(raw.get("modelUsage") or {})}
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps({"message": message, "usage": usage, "raw_result": raw.get("result")},
                                 sort_keys=True, indent=1), encoding="utf-8")
        self._log(tag, key, usage, 0.0, False, latency)
        return {"message": message, "usage": usage, "cost": 0.0, "cached": False, "latency_s": latency}

    def _post(self, body: dict) -> tuple[dict, float]:
        headers = {"Authorization": f"Bearer {config.openrouter_key()}", "X-Title": "remembrane"}
        last = None
        for attempt in range(4):
            t0 = time.time()
            try:
                r = httpx.post(f"{config.OPENROUTER_BASE}/chat/completions", json=body, headers=headers, timeout=120)
                data = r.json()
                if r.status_code == 200 and "error" not in data and data.get("choices"):
                    return data, time.time() - t0
                last = f"HTTP {r.status_code}: {json.dumps(data.get('error', data))[:300]}"
                if r.status_code not in (408, 429, 500, 502, 503, 504) and "error" not in data:
                    break
                if r.status_code in (400, 401, 402, 403, 404):
                    break
            except (httpx.HTTPError, ValueError) as e:
                last = f"{type(e).__name__}: {e}"
            time.sleep(2 ** (attempt + 1))
        raise RuntimeError(f"OpenRouter call failed: {last}")

    def _log(self, tag: str, key: str, usage: dict, cost: float, cached: bool, latency: float) -> None:
        self.spent += cost
        self.calls += 1
        self.tokens_in += int(usage.get("prompt_tokens") or 0)
        self.tokens_out += int(usage.get("completion_tokens") or 0)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        details = usage.get("completion_tokens_details") or {}
        row = {
            "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "run_id": self.run_id,
            "tag": tag,
            "model": self.model,
            "provider": self.provider,
            "key": key[:16],
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "reasoning_tokens": details.get("reasoning_tokens"),
            "cache_read_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
            "cost": cost,
            "cached": cached,
            "latency_s": round(latency, 3),
        }
        # Paid calls always land in the real ledger, whatever log the caller chose.
        path = self.log_path if cached else config.LLM_CALL_LOG
        path.parent.mkdir(parents=True, exist_ok=True)
        with _ledger_lock, open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


_CLI_TOOL_PREAMBLE = """OUTPUT FORMAT. In this session you have no callable functions, and you must not try to call any.
Instead, you request operations by WRITING them into your JSON reply; the caller performs every operation you write
and that is the only way to perform them (it always works). Reply with a JSON object
{"content": <text>, "operations": [{"name": <operation name>, "arguments": <object matching its parameters>}, ...]}.
When no operation is needed, put your answer in content and operations = []. Results of earlier operations appear in
the conversation as TOOL RESULT lines. Available operations (one JSON per line):"""
_CLI_TOOL_SCHEMA = {"type": "object", "properties": {
    "content": {"type": "string"},
    "operations": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string"}, "arguments": {"type": "object"}}, "required": ["name", "arguments"]}}},
    "required": ["content", "operations"]}
_CLI_DIR = Path(os.environ.get("REMEMBRANE_CLI_DIR", "/tmp/remembrane_claude_cli"))


def _flatten(messages: list[dict]) -> str:
    """Render a multi-turn conversation as one prompt (headless Claude takes a single turn)."""
    if len(messages) == 1 and messages[0].get("role") == "user":
        return messages[0]["content"] if isinstance(messages[0]["content"], str) else json.dumps(messages[0]["content"])
    out = []
    for m in messages:
        role = m.get("role")
        content = m.get("content") or ""
        if not isinstance(content, str):
            content = json.dumps(content)
        if role == "user":
            out.append(f"USER: {content}")
        elif role == "assistant":
            line = f"ASSISTANT: {content}".rstrip()
            for tc in m.get("tool_calls") or []:
                line += f"\n[ASSISTANT REQUESTED OPERATION {tc['function']['name']} id={tc['id']} args={tc['function'].get('arguments')}]"
            out.append(line)
        elif role == "tool":
            out.append(f"TOOL RESULT (id={m.get('tool_call_id')}): {content}")
    out.append("Continue as the ASSISTANT: reply to the conversation above.")
    return "\n\n".join(out)


def _run_claude(model: str, system: str, prompt: str, schema: dict | None) -> tuple[dict, float]:
    import subprocess

    _CLI_DIR.mkdir(parents=True, exist_ok=True)
    from remembrane.llm import claude_bin   # on PATH, or Claude Code's bundled binary
    cmd = [claude_bin(), "-p", "--model", model, "--output-format", "json", "--system-prompt", system or " ",
           "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]
    if schema:
        cmd += ["--json-schema", json.dumps(schema)]
    last = ""
    # Long backoff: subscription rate limits recover in minutes, and unattended runs must survive them.
    for wait in (5, 30, 60, 120, 300, 600, 900):
        t0 = time.time()
        try:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=600, cwd=_CLI_DIR)
            data = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
            if proc.returncode == 0 and not data.get("is_error") and (data.get("result") is not None
                                                                      or data.get("structured_output") is not None):
                return data, time.time() - t0
            last = f"rc={proc.returncode} {str(data.get('result') or proc.stderr or proc.stdout)[:300]}"
        except (subprocess.TimeoutExpired, ValueError) as e:
            last = f"{type(e).__name__}: {e}"
        time.sleep(wait)
    raise RuntimeError(f"claude -p failed: {last}")


def _cli_message(raw: dict, tools: bool, schema: dict | None) -> dict:
    so = raw.get("structured_output")
    if so is None and schema:
        try:
            so = parse_json(raw.get("result") or "")
        except (ValueError, json.JSONDecodeError):
            so = None
    if tools:
        so = so or {"content": raw.get("result") or "", "operations": []}
        msg = {"role": "assistant", "content": so.get("content") or ""}
        calls = [c for c in (so.get("operations") or so.get("tool_calls") or []) if isinstance(c, dict) and c.get("name")]
        if calls:
            msg["tool_calls"] = [{"id": f"call_{i}_{hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest()[:8]}",
                                  "type": "function",
                                  "function": {"name": c["name"], "arguments": json.dumps(c.get("arguments") or {})}}
                                 for i, c in enumerate(calls)]
        return msg
    if schema and so is not None:
        return {"role": "assistant", "content": json.dumps(so)}
    return {"role": "assistant", "content": raw.get("result") or ""}


def _with_cache_breakpoint(messages: list[dict]) -> list[dict]:
    out = [dict(m) for m in messages]
    for m in out:
        if m.get("role") == "system" and isinstance(m.get("content"), str):
            m["content"] = [{"type": "text", "text": m["content"], "cache_control": {"type": "ephemeral"}}]
            break
    return out


def parse_json(text: str) -> dict:
    """Parse a JSON object from a model reply, tolerating code fences and leading prose."""
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("\n") + 1:] if "\n" in t else t
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"no JSON object in reply: {text[:120]!r}")
    return json.loads(t[start:end + 1])


# --- small helpers the runners share ----------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def _enc():
    import tiktoken
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_enc().encode(text))


def quiet_logs() -> None:
    import logging
    for name in ("httpx", "httpx2", "mcp", "uvicorn", "uvicorn.error", "uvicorn.access", "mem0", "qdrant_client",
                 "sentence_transformers", "transformers", "huggingface_hub", "graphiti_core", "neo4j"):
        logging.getLogger(name).setLevel(logging.WARNING)
