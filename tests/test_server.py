"""The core HTTP API: tokens, owner-only controls, validated policy edits, bindings and revocation, scoped answers,
the audit."""

import pytest
from starlette.testclient import TestClient

from remembrane import server
from remembrane.portal.accounts import Accounts
from tests.test_render import P, TODAY, scenario


@pytest.fixture()
def client(monkeypatch):
    s = scenario()
    monkeypatch.setattr(server, "_store", s)
    monkeypatch.setattr(server, "llm", lambda: None)          # no network in tests: the broad plan
    monkeypatch.setenv("REMEMBRANE_ALLOW_AS_OF", "1")
    owner = server.init(P)
    return TestClient(server.app), owner, s


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


def _level(s, level):
    """The person's delegation level, as they would set it in the portal."""
    Accounts(s).set_setting(P, "delegation", level)


def test_no_token_no_answer(client):
    c, _, _ = client
    assert c.post("/context", json={"questions": ["x"]}).status_code == 401
    assert c.post("/context", json={"questions": ["x"]}, headers=_h("nope")).status_code == 401


def test_the_owner_edits_policies_through_one_validated_path(client):
    c, owner, s = client
    _level(s, "full_control")
    pols = c.get("/policies", headers=_h(owner)).json()["policies"]
    assert pols["fitness"]["version"] == 1
    bad = c.put("/policies/fitness", json={"class": "non_clinical", "categories": ["cond_typo"]}, headers=_h(owner))
    assert bad.status_code == 400 and "unknown category" in bad.json()["error"]
    ok = c.put("/policies/fitness", json={**s.policy(P, "fitness"), "categories": ["cond_musculoskeletal"]},
               headers=_h(owner))
    assert ok.json()["version"] == 2
    assert c.get("/policies/fitness", headers=_h(owner)).json()["versions"] == [1, 2]


def test_a_bound_agent_gets_its_scope_and_nothing_else(client):
    c, owner, s = client
    _level(s, "assign_roles")
    r = c.post("/bindings", json={"agent": {"provider": "nanda-index", "id": "coach-7", "verified_how": "registry"},
                                  "policy": "fitness"}, headers=_h(owner))
    coach = r.json()["token"]
    ans = c.post("/context", json={"questions": ["Anything I should know?"], "as_of": TODAY}, headers=_h(coach))
    assert ans.status_code == 200 and "Back strain" in ans.text and "sertraline" not in ans.text
    assert "it_" not in ans.text
    assert c.get("/policies", headers=_h(coach)).status_code == 403            # owner-only
    assert c.get("/questions", headers=_h(coach)).json()["questions"]
    c.delete("/bindings/nanda-index:coach-7", headers=_h(owner))
    assert c.post("/context", json={"questions": ["x"]}, headers=_h(coach)).status_code == 401
    audit = c.get("/audit", headers=_h(owner)).json()
    assert audit["disclosures"][0]["requester"] == "nanda-index:coach-7"
    assert [g["event"] for g in audit["grants"]][-2:] == ["binding.grant", "binding.revoke"]


def test_under_ask_me_a_grant_waits_for_the_person_and_policies_stay_theirs(client):
    c, owner, s = client                                     # the default level: Ask me
    r = c.post("/bindings", json={"agent": {"provider": "nanda", "id": "coach-7"}, "policy": "fitness",
                                  "until": "2099-01-01"}, headers=_h(owner))
    assert r.status_code == 202 and r.json()["status"] == "pending" and "token" not in r.json()
    assert "/approve/" in r.json()["approval_link"]
    assert s.binding(P, "nanda:coach-7") is None
    rid = r.json()["request"]
    assert c.get(f"/approvals/{rid}", headers=_h(owner)).json() == {"request": rid, "status": "pending",
                                                                    "agent": "nanda:coach-7", "policy": "fitness"}
    assert c.put("/policies/fitness", json=s.policy(P, "fitness"), headers=_h(owner)).status_code == 403
    _level(s, "assign_roles")
    assert c.put("/policies/fitness", json=s.policy(P, "fitness"), headers=_h(owner)).status_code == 403


@pytest.mark.parametrize("level", ["ask_me", "assign_roles", "full_control"])
def test_owner_rights_are_never_granted_through_the_api(client, level):
    c, owner, s = client
    _level(s, level)
    r = c.post("/bindings", json={"agent": {"provider": "nanda", "id": "x"}, "policy": "owner"}, headers=_h(owner))
    assert r.status_code == 403 and s.binding(P, "nanda:x") is None


def test_notices_are_for_the_persons_own_agent_which_marks_them_read(client):
    c, owner, s = client
    _level(s, "assign_roles")
    coach = c.post("/bindings", json={"agent": {"provider": "nanda", "id": "coach"}, "policy": "fitness"},
                   headers=_h(owner)).json()["token"]
    c.post("/bindings", json={"agent": {"provider": "nanda", "id": "therapy"}, "policy": "therapist"}, headers=_h(owner))
    assert c.get("/notices", headers=_h(coach)).status_code == 403          # who else has access is not its business
    assert c.post("/notices/read", json={}, headers=_h(coach)).status_code == 403
    got = c.get("/notices", headers=_h(owner)).json()["notices"]
    assert [n["payload"]["agent"] for n in got] == ["nanda:coach", "nanda:therapy"]
    assert c.post("/notices/read", json={"ids": [got[0]["id"]]}, headers=_h(owner)).json() == {"marked_read": 1}
    assert [n["payload"]["agent"] for n in c.get("/notices", headers=_h(owner)).json()["notices"]] == ["nanda:therapy"]
    assert c.post("/notices/read", json={}, headers=_h(owner)).json() == {"marked_read": 1}
    assert c.get("/notices", headers=_h(owner)).json()["notices"] == []
    assert c.post("/notices/read", json={"ids": "all"}, headers=_h(owner)).status_code == 400


def test_ending_access_through_the_api_ends_the_tokens_too_and_tells_the_person(client):
    c, owner, s = client
    _level(s, "assign_roles")
    coach = c.post("/bindings", json={"agent": {"provider": "nanda", "id": "coach"}, "policy": "fitness"},
                   headers=_h(owner)).json()["token"]
    c.post("/notices/read", json={}, headers=_h(owner))
    assert c.delete("/bindings/nanda:coach", headers=_h(owner)).json() == {"revoked": "nanda:coach"}
    assert c.post("/context", json={"questions": ["x"]}, headers=_h(coach)).status_code == 401   # the token is gone
    [n] = c.get("/notices", headers=_h(owner)).json()["notices"]
    assert n["type"] == "access.ended" and n["payload"]["agent"] == "nanda:coach"
    assert c.delete("/bindings/nanda:coach", headers=_h(owner)).status_code == 404
