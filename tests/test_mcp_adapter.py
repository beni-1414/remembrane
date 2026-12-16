"""The MCP adapter (src/remembrane/mcp_adapter.py) is a thin layer over the HTTP API: every call goes to the server,
which decides from the token. Here its HTTP calls are routed to the portal's app in process."""

import asyncio

from starlette.testclient import TestClient

from remembrane import mcp_adapter as m
from remembrane.portal.accounts import Accounts
from remembrane.portal.app import build
from tests.test_render import TODAY, scenario

OWNER_TOOLS = {"capture_conversation", "checkin_questions", "checkin_answers", "list_policies", "grant_access",
               "approval_status", "notices", "mark_notices_read",
               "end_access", "audit"}


def _wired(monkeypatch, level="assign_roles"):
    store = scenario()
    c = TestClient(build(store, today=TODAY))
    tok = c.post("/api/setup", json={"agent": {"provider": "nanda", "id": "mine"}, "person": {"name": "Sam"}}).json()
    monkeypatch.setattr(m.httpx, "request", lambda method, url, timeout=None, **kw: c.request(method, url, **kw))
    monkeypatch.setenv("REMEMBRANE_URL", "http://testserver/api")
    monkeypatch.setenv("REMEMBRANE_TOKEN", tok["owner_token"])
    Accounts(store).set_setting(tok["person"], "delegation", level)
    return c


def test_the_adapter_offers_the_reading_tools_the_owner_tools_and_the_skill():
    names = {t.name for t in asyncio.run(m.mcp.list_tools())}
    assert {"ask_health_memory", "recommended_questions"} | OWNER_TOOLS <= names
    assert "Redirect instead of relaying" in m.mcp.instructions and "remembrane://skill" in m.mcp.instructions


def test_the_owner_tools_reach_the_api_and_another_agent_is_refused(monkeypatch):
    _wired(monkeypatch)
    assert "fitness" in m.list_policies()["policies"]
    assert isinstance(m.checkin_questions(), list)
    assert m.grant_access("nanda", "x", "owner", "2027-01-01").startswith("(refused")
    grant = m.grant_access("nanda", "coach", "fitness", "2099-01-01", name="Coach")
    assert grant["status"] == "granted" and grant["agent"] == "nanda:coach" and grant["token"]
    assert [n["type"] for n in m.notices()] == ["access.granted"]
    assert m.mark_notices_read() == {"marked_read": 1} and m.notices() == []
    monkeypatch.setenv("REMEMBRANE_TOKEN", grant["token"])            # now acting as the coach
    assert m.audit().startswith("(refused") and m.checkin_questions().startswith("(refused")
    assert m.notices().startswith("(refused")
    assert isinstance(m.ask_health_memory(["What injuries should I plan around?"]), str)


def test_the_skill_resource_carries_the_server_address(monkeypatch):
    monkeypatch.setenv("REMEMBRANE_URL", "https://rm.example.org/api")
    text = m.skill()
    assert "https://rm.example.org/for-agents.md" in text and "<server>" not in text


def test_under_ask_me_grant_access_returns_the_approval_link_for_the_person(monkeypatch):
    _wired(monkeypatch, level="ask_me")
    r = m.grant_access("nanda", "coach", "fitness", "2099-01-01")
    assert r["status"] == "pending" and "token" not in r and "/approve/" in r["approval_link"]
    assert m.approval_status(r["request"])["status"] == "pending"
