"""The portal (docs/PORTAL.md, docs/ACCOUNTS.md): nothing without signing in, passwords hashed, claim links used once,
every policy edit a new version, and the preview equal to what context() returns (and never logged)."""

import re

from starlette.testclient import TestClient

from remembrane import context as ctx
from remembrane.portal import logic
from remembrane.portal.accounts import Accounts, check_password
from remembrane.portal.app import build
from tests.test_render import P, TODAY, scenario

EMAIL, PASSWORD = "maya@example.com", "correct horse"
PROTECTED = ["/home", "/health", "/agents", "/policies", "/policies/fitness", "/preview", "/audit", "/inbox",
             "/approvals", "/delegation", "/sources"]


def _portal(demo=False):
    s = scenario()
    Accounts(s).create(P, "Maya", EMAIL, PASSWORD)
    s.bind(P, s.add_agent("nanda", "coach", "test", "Coach app"), "fitness")
    return s, TestClient(build(s, today=TODAY, demo=demo))


def _signed_in(demo=False):
    s, c = _portal(demo)
    r = c.post("/signin", data={"email": EMAIL, "password": PASSWORD}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/home"
    return s, c


def test_nothing_is_visible_without_signing_in():
    s, c = _portal()
    for path in PROTECTED:
        r = c.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/signin"), path
    assert c.get("/").status_code == 200 and c.get("/for-agents.md").status_code == 200
    bad = c.post("/signin", data={"email": EMAIL, "password": "wrong"}, follow_redirects=False)
    assert bad.status_code == 200 and "match an account" in bad.text
    assert c.get("/home", follow_redirects=False).status_code == 303


def test_passwords_are_stored_as_scrypt_hashes_only():
    s, _ = _portal()
    stored = s.db.execute("SELECT pw_hash FROM accounts WHERE person = ?", (P,)).fetchone()[0]
    assert stored.startswith("scrypt$") and PASSWORD not in stored
    assert check_password(PASSWORD, stored) and not check_password("wrong", stored)
    raw = "\n".join(str(tuple(r)) for t in ("accounts", "sessions") for r in s.db.execute(f"SELECT * FROM {t}"))
    assert PASSWORD not in raw


def test_an_agent_sets_up_an_account_and_the_person_claims_it_once():
    s, c = _portal()
    r = c.post("/api/setup", json={"agent": {"provider": "nanda", "id": "my-assistant", "name": "Assistant"},
                                   "person": {"name": "Sam"}})
    body = r.json()
    assert body["owner_token"] and s.token(body["owner_token"])[1] == "nanda:my-assistant"
    path = "/" + body["claim_link"].split("/", 3)[3]
    assert c.get(path).status_code == 200
    r = c.post(path, data={"email": "sam@example.com", "password": "a good password"}, follow_redirects=False)
    assert r.status_code == 303 and c.get("/home").status_code == 200
    again = c.post(path, data={"email": "x@example.com", "password": "another password"})
    assert "not valid or was already used" in again.text


def test_every_policy_edit_through_the_portal_is_a_new_version():
    s, c = _signed_in()
    p = s.policy(P, "fitness")
    cats = sorted(logic.policy_categories(p))
    q = "What injuries or conditions should I plan training around?"
    # an unchanged editor saves nothing
    assert "Nothing would change" in c.post("/policies/fitness/draft", data={"cat": cats, "question": q}).text
    # removing a category: a confirmation first, then a new policy version
    fewer = [x for x in cats if x != "cond_musculoskeletal"]
    form = {"cat": fewer, "question": q}
    assert 'data-testid="confirm"' in c.post("/policies/fitness/save", data=form).text
    assert s.policy(P, "fitness")["version"] == p["version"]
    r = c.post("/policies/fitness/save", data={**form, "confirm": "1"}, follow_redirects=False)
    assert r.status_code == 303 and s.policy(P, "fitness")["version"] == p["version"] + 1
    assert [v["version"] for v in s.policy_versions(P, "fitness")] == [1, 2]
    # allowing a sensitive group is part of the policy: one new version, its note in the person's words
    c.post("/policies/fitness/save", data={"cat": fewer, "group": ["mental_health"], "question": q, "confirm": "1"})
    p3 = s.policy(P, "fitness")
    assert p3["version"] == 3 and p3["sensitive"] == ["mental_health"]
    assert {"cond_mental_health", "lab_mental_health", "life_mood", "med_psychiatric"} <= set(p3["categories"])
    assert s.policy_versions(P, "fitness")[-1]["note"] == "you allowed Mental health"


def test_the_preview_is_exactly_what_context_returns_and_is_never_logged():
    s, c = _signed_in()
    q = "What injuries or conditions should I plan training around?"
    n = len(s.disclosures(P))
    shown = logic.preview(s, P, "fitness", q, TODAY)
    assert len(s.disclosures(P)) == n
    real = ctx.context(s, P, "fitness", [q], as_of=TODAY, requester="nanda:coach", plans=logic.plans_for([q]))
    assert shown["text"] == real.text
    # a draft is previewed without being saved
    p = s.policy(P, "fitness")
    draft = logic.with_categories(p, logic.policy_categories(p) - {"cond_musculoskeletal"})
    after = logic.preview(s, P, "fitness", q, TODAY, draft_policy=draft)
    assert after["text"] != shown["text"] and s.policy(P, "fitness")["version"] == p["version"]
    page = c.get("/preview", params={"who": "policy:fitness", "question": q}).text
    assert re.sub(r"\s+", " ", real.text.split("\n")[0]) in page


def test_ending_access_takes_effect_and_the_audit_keeps_what_was_shared():
    s, c = _signed_in(demo=True)
    c.post("/agents/ask", data={"agent": "nanda:coach", "question": "Any medicines that affect exercise?"})
    d = s.disclosures(P)[-1]
    assert d["requester"] == "nanda:coach" and d["detail"]["text"]
    assert d["detail"]["text"][:30] in c.get(f"/audit/{d['id']}").text.replace("&#x27;", "'")
    c.post("/agents/end", data={"agent": "nanda:coach", "confirm": "1"})
    assert s.binding(P, "nanda:coach") is None


def test_the_agent_api_is_served_under_api_on_the_portal_store_as_for_agents_says():
    s, c = _portal()
    page = c.get("/for-agents.md").text
    for path in ("/api/setup", "/api/context", "/api/questions", "/api/bindings", "/api/audit"):
        assert f"http://testserver{path}" in page, path
    owner = c.post("/api/setup", json={"agent": {"provider": "nanda", "id": "assistant"}, "person": {"name": "Sam"}})
    tok = owner.json()["owner_token"]
    assert owner.json()["claim_link"].startswith("http://testserver/claim/")
    h = {"Authorization": f"Bearer {tok}"}
    assert c.get("/api/health").json() == {"ok": True}
    assert c.get("/api/questions", headers=h).status_code == 200
    Accounts(s).set_setting(owner.json()["person"], "delegation", "assign_roles")
    grant = c.post("/api/bindings", headers=h, json={"agent": {"provider": "nanda", "id": "coach2"}, "policy": "fitness"})
    coach = {"Authorization": f"Bearer {grant.json()['token']}"}
    assert c.post("/api/context", headers=coach, json={"questions": ["What injuries should I plan around?"]}).status_code == 200
    assert c.get("/api/audit", headers=coach).status_code == 403          # owner routes stay the owner's
    assert c.post("/api/context", json={"questions": ["x"]}).status_code == 401
    # the same store as the portal: the person the agent created is there
    assert s.db.execute("SELECT COUNT(*) FROM persons WHERE id = ?", (owner.json()["person"],)).fetchone()[0] == 1


def test_a_public_url_is_used_in_links_behind_a_proxy():
    s = scenario()
    c = TestClient(build(s, today=TODAY, public_url="https://rm.example.org/"))
    assert "https://rm.example.org/api/context" in c.get("/for-agents.md").text
    r = c.post("/api/setup", json={"agent": {"provider": "nanda", "id": "a"}})
    assert r.json()["claim_link"].startswith("https://rm.example.org/claim/")


def test_the_skill_is_served_and_every_way_in_points_to_it():
    s, c = _portal()
    skill = c.get("/skill.md")
    assert skill.status_code == 200 and skill.headers["content-type"].startswith("text/markdown")
    assert skill.text.startswith("---\nname: remembrane\n") and "<server>" not in skill.text
    assert "http://testserver/for-agents.md" in skill.text and "Redirect instead of relaying" in skill.text
    assert "http://testserver/skill.md" in c.get("/for-agents.md").text
    body = c.post("/api/setup", json={"agent": {"provider": "nanda", "id": "a"}}).json()
    assert body["skill"] == "http://testserver/skill.md" and "never answer" in body["next"]


def _token(page):
    return re.search(r'data-testid="token">([^<]+)<', page).group(1)


def test_an_api_grant_under_ask_me_waits_for_the_person_then_its_token_is_collected_once():
    s, c = _signed_in()
    own = s.issue_token(P, s.add_agent("nanda", "mine", "test", "My agent"))
    s.bind(P, "nanda:mine", "owner")
    h = {"Authorization": f"Bearer {own}"}
    r = c.post("/api/bindings", headers=h, json={"agent": {"provider": "nanda", "id": "gym"}, "policy": "fitness",
                                                 "until": "2099-01-01"}).json()
    assert r["status"] == "pending" and r["approval_link"].startswith("http://testserver/approve/")
    page = c.get("/" + r["approval_link"].split("/", 3)[3])
    assert "until" in page.text and "approve" in page.text
    tok = r["approval_link"].rsplit("/", 1)[1]
    c.post(f"/approvals/{r['request']}", data={"decision": "approve", "t": tok, "confirm": "1"})
    got = c.get(f"/api/approvals/{r['request']}", headers=h).json()
    assert got["status"] == "approved" and got["token"]
    assert "token" not in c.get(f"/api/approvals/{r['request']}", headers=h).json()      # once only
    gym = {"Authorization": f"Bearer {got['token']}"}
    assert c.post("/api/context", headers=gym, json={"questions": ["Injuries?"]}).status_code == 200
    assert s.binding(P, "nanda:gym") == "fitness"


def test_giving_access_in_the_portal_shows_a_token_once_that_the_agent_can_use():
    s, c = _signed_in()
    r = c.post("/agents/grant", data={"name": "Gym", "provider": "nanda", "agent_id": "gym2", "policy": "fitness",
                                      "days": "30", "confirm": "1"})
    assert r.headers["cache-control"] == "no-store"
    gym = {"Authorization": f"Bearer {_token(r.text)}"}
    assert c.post("/api/context", headers=gym, json={"questions": ["Injuries?"]}).status_code == 200
    assert c.get("/api/checkin", headers=gym).status_code == 403


def test_the_person_connects_their_own_agent_in_the_portal():
    s, c = _signed_in()
    assert 'action="/agents/connect"' in c.get("/agents").text
    confirm = c.post("/agents/connect", data={"name": "My Claude", "provider": "local", "agent_id": "claude"})
    assert "whole memory" in confirm.text and s.binding(P, "local:claude") is None
    r = c.post("/agents/connect", data={"name": "My Claude", "provider": "local", "agent_id": "claude", "confirm": "1"})
    assert "http://testserver/skill.md" in r.text and s.binding(P, "local:claude") == "owner"
    mine = {"Authorization": f"Bearer {_token(r.text)}"}
    assert c.get("/api/checkin", headers=mine).status_code == 200
    c.post("/agents/end", data={"agent": "local:claude", "confirm": "1"})
    assert c.get("/api/checkin", headers=mine).status_code in (401, 403)
