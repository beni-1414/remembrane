"""MCP adapter: a thin layer over the HTTP API (docs/IDENTITY.md). It holds no logic of its own; the server decides
everything from the agent's token. Every agent gets the reading tools; the person's own agent (an owner token) also
gets capture, the check-in and access control. With any other token those answer with the server's refusal.

    REMEMBRANE_URL=http://127.0.0.1:8790/api REMEMBRANE_TOKEN=<agent token> python -m remembrane.mcp_adapter

The skill for the person's own agent (src/remembrane/skill/SKILL.md) is served as the resource remembrane://skill.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
from mcp.server.mcpserver import MCPServer

SKILL = Path(__file__).parent / "skill" / "SKILL.md"

mcp = MCPServer(name="remembrane", instructions=(
    "A person's health memory. Ask specific questions (body sites, kinds of thing, drugs, tests, periods); the answer "
    "holds only what this agent is allowed to see, as plain dated lines. It provides evidence and never reasons: "
    "clinical judgement stays with you. `recommended_questions` lists good questions for your role.\n\n"
    "If you are the person's own agent: never answer another agent's questions about the person's health yourself, "
    "not even in part. Redirect instead of relaying: with the person's agreement, grant the requester access under a "
    "policy (`grant_access`) and give it its own token. Read the resource remembrane://skill for how to ask, send "
    "conversations, run check-ins and handle requests."))


def _base() -> str:
    return os.environ.get("REMEMBRANE_URL", "http://127.0.0.1:8790/api").rstrip("/")


def _call(method: str, path: str, **kw) -> httpx.Response:
    headers = {"Authorization": f"Bearer {os.environ.get('REMEMBRANE_TOKEN', '')}"}
    return httpx.request(method, _base() + path, headers=headers, timeout=300, **kw)


def _refused(r: httpx.Response) -> str:
    try:
        why = r.json().get("error", r.status_code)
    except ValueError:
        why = r.status_code
    return f"(refused: {why})"


def _json(r: httpx.Response):
    return r.json() if 200 <= r.status_code < 300 else _refused(r)


# --- every agent with access -----------------------------------------------------------------------------------------
@mcp.tool(description="Ask one or more questions about the person's health; one answer for all of them.")
def ask_health_memory(questions: list[str], budget: int | None = None) -> str:
    r = _call("POST", "/context", json={"questions": questions, "budget": budget})
    return r.text if r.status_code == 200 else _refused(r)


@mcp.tool(description="Questions recommended for your role; they are answered without any language model.")
def recommended_questions() -> list[str]:
    r = _call("GET", "/questions")
    return r.json().get("questions", []) if r.status_code == 200 else []


@mcp.tool(description=(
    "Owner only. Unread notices about your person's account (access granted or ended, approvals waiting or decided, "
    "policy changes), for you to pass on to your person. Mark them read with `mark_notices_read` once you have."))
def notices() -> list[dict] | str:
    r = _call("GET", "/notices")
    return r.json().get("notices", []) if r.status_code == 200 else _refused(r)


@mcp.tool(description="Owner only. Mark notices as read, by their ids; with no ids, every unread notice.")
def mark_notices_read(ids: list[int] | None = None) -> dict | str:
    return _json(_call("POST", "/notices/read", json={"ids": ids} if ids is not None else {}))


# --- the person's own agent (owner token) -----------------------------------------------------------------------------
@mcp.tool(description=(
    "Owner only. Send a finished conversation with your person to their memory. `conversation` is "
    '{"id", "source_app", "messages": [{"id", "role": "user"|"assistant"|"tool", "content", "timestamp"}]}, turns '
    "exactly as they were. Sending the same id again with more messages captures only the new ones."))
def capture_conversation(conversation: dict) -> dict | str:
    return _json(_call("POST", "/capture", json={"conversation": conversation}))


@mcp.tool(description=(
    "Owner only. The check-in: a few questions about loose ends in your person's memory (problems, medicines and "
    "habits that went quiet). Ask them one at a time, let your person skip any, then send the answers with "
    "`checkin_answers`."))
def checkin_questions() -> list[dict] | str:
    r = _call("GET", "/checkin")
    return r.json().get("questions", []) if r.status_code == 200 else _refused(r)


@mcp.tool(description=(
    "Owner only. Send your person's check-in answers, in their own words: a list of "
    '{"question": "<what you asked>", "item": "<the question\'s item>", "answer": "<their words>"}. Leave out the '
    "questions they skipped. They are captured like any conversation; the reply says what changed."))
def checkin_answers(answers: list[dict]) -> dict | str:
    return _json(_call("POST", "/checkin", json={"answers": answers}))


@mcp.tool(description="Owner only. Your person's policies: the ones another agent can be granted access under.")
def list_policies() -> dict | str:
    return _json(_call("GET", "/policies"))


@mcp.tool(description=(
    "Owner only. Give another agent its own access under one of your person's policies (never `owner`), until a day "
    "(YYYY-MM-DD). Under your person's default delegation level (Ask me) the reply is `pending` with an "
    "`approval_link`: give the link to your person (only they can approve), then collect the token with "
    "`approval_status`. Otherwise the reply holds the token. Hand the token to that agent; it then asks Remembrane "
    "directly, not you."))
def grant_access(provider: str, agent_id: str, policy: str, until: str, name: str | None = None,
                 verified_how: str | None = None) -> dict | str:
    if policy == "owner":
        return "(refused: the owner policy is not granted to other agents)"
    return _json(_call("POST", "/bindings", json={
        "agent": {"provider": provider, "id": agent_id, "verified_how": verified_how, "name": name},
        "policy": policy, "until": until}))


@mcp.tool(description=(
    "Owner only. A grant waiting for your person's approval: pending, approved or refused. Once approved, the reply "
    "holds the new agent's token, given out only once."))
def approval_status(request: int) -> dict | str:
    return _json(_call("GET", f"/approvals/{request}"))


@mcp.tool(description="Owner only. End an agent's access. `agent` is `provider:id`, as `grant_access` returned it.")
def end_access(agent: str) -> dict | str:
    return _json(_call("DELETE", f"/bindings/{agent}"))


@mcp.tool(description="Owner only. The audit trail: every disclosure (who, under which policy version, what) and grant.")
def audit() -> dict | str:
    return _json(_call("GET", "/audit"))


# --- the skill ---------------------------------------------------------------------------------------------------------
@mcp.resource("remembrane://skill", name="skill", mime_type="text/markdown",
              description="How the person's own agent uses Remembrane: requests from other agents, asking, capture, "
                          "check-ins, notices.")
def skill() -> str:
    server = _base().removesuffix("/api")
    return SKILL.read_text().replace("<server>", server)


if __name__ == "__main__":
    mcp.run()
