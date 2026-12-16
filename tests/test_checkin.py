"""The check-in (docs/PORTAL.md, "The record keeper"): questions from the record alone, answers captured as an ordinary
conversation (agent questions, the person's answers), in the portal and through the owner's API."""

import pytest
from starlette.testclient import TestClient

from remembrane import checkin, ingest
from remembrane.portal import demo
from remembrane.portal.app import build
from remembrane.store import Store

TODAY = "2026-12-01"


@pytest.fixture()
def natalie(tmp_path):
    db = tmp_path / "demo.sqlite"
    info = demo.seed(db)
    return Store(db), info


def test_questions_cover_each_kind_of_loose_end_in_turn(natalie):
    s, _ = natalie
    qs = checkin.questions(s, demo.PERSON, TODAY)
    assert len(qs) == checkin.MAX_QUESTIONS
    assert {q["about"] for q in qs} == {"no news"}       # not disagreements (rule 6.12) nor missed plans (no state)
    assert [q["last_news"] for q in qs] == sorted((q["last_news"] for q in qs), reverse=True)
    assert all(q["last_news"] >= "2025-12-01" for q in qs)          # only what capture can still attach an answer to
    assert "you mentioned low energy" in qs[0]["text"]              # titles read mid-sentence in lower case


def test_the_conversation_has_the_questions_as_agent_turns_and_leaves_out_skipped_ones():
    conv = checkin.conversation("p", [{"question": "Still taking metformin?", "answer": "Nope, stopped in May",
                                       "item": "it_1"},
                                      {"question": "Did the MRI happen?", "answer": "  "}], TODAY, now="t")
    assert conv["source_app"] == checkin.SOURCE_APP and conv["id"] == "checkin_p_t"
    assert [(m["role"], m["content"]) for m in conv["messages"]] == [
        ("assistant", "Still taking metformin?"), ("user", "Nope, stopped in May")]
    assert conv["asked_about"] == {"m2": "it_1"}


def _chat_data(page):
    import json
    return json.loads(page.split('id="checkin-data">', 1)[1].split("</script>", 1)[0].replace("<\\/", "</"))


def test_the_chat_sends_the_answers_through_ordinary_capture(natalie, monkeypatch):
    s, _ = natalie
    seen = {}

    def fake_capture(raw, person, store, llm, gate, **kw):
        seen.update(raw=raw, person=person, through=kw.get("captured_through"), asked=kw.get("asked_about"))
        store.record_conversation(person, raw["id"], raw["source_app"], kw.get("captured_through"), {}, seen=2)
        return {"status": "captured", "extractions": []}

    monkeypatch.setattr(ingest, "capture", fake_capture)
    monkeypatch.setattr("remembrane.server.llm", lambda: None)
    c = TestClient(build(s, today=TODAY))
    c.post("/signin", data={"email": demo.EMAIL, "password": demo.PASSWORD})
    page = c.get("/health").text
    data = _chat_data(page)
    assert data["name"] == "Natalie" and len(data["questions"]) == checkin.MAX_QUESTIONS
    assert data["questions"][0]["topic"] == "low energy" and 'id="chat-input"' in page
    q0 = data["questions"][0]
    r = c.post("/checkin", data={"q0": q0["text"], "i0": q0["item"], "a0": "Still tired, same as before.",
                                 "q1": "Did it happen?", "a1": ""}, headers={"Accept": "application/json"})
    assert r.status_code == 200 and "memory_html" in r.json() and r.json()["conversation"].startswith("checkin_")
    assert seen["person"] == demo.PERSON and seen["through"] == "portal, signed in"
    assert [m["content"] for m in seen["raw"]["messages"]] == [q0["text"], "Still tired, same as before."]
    assert seen["asked"] == {"m2": q0["item"]}


def test_no_answers_saves_nothing(natalie, monkeypatch):
    s, _ = natalie
    monkeypatch.setattr(ingest, "capture", lambda *a, **k: pytest.fail("nothing to capture"))
    c = TestClient(build(s, today=TODAY))
    c.post("/signin", data={"email": demo.EMAIL, "password": demo.PASSWORD})
    r = c.post("/checkin", data={"q0": "Still taking it?", "a0": ""}, headers={"Accept": "application/json"})
    assert r.json() == {"items": []}


def test_touched_lists_the_items_a_conversation_wrote_to(natalie):
    s, _ = natalie
    conv = s.db.execute("SELECT conversation FROM mentions m JOIN items i ON i.id = m.item WHERE i.person = ? "
                        "AND conversation IS NOT NULL LIMIT 1", (demo.PERSON,)).fetchone()[0]
    got = checkin.touched(s, demo.PERSON, conv)
    assert got and all(t["title"] for t in got) and any(t["new"] for t in got)


def test_only_the_owners_agent_gets_the_questions_through_the_api(natalie, monkeypatch):
    s, info = natalie
    monkeypatch.setattr("remembrane.server._today", lambda: TODAY)
    c = TestClient(build(s, today=TODAY))
    owner = s.issue_token(demo.PERSON, info["agents"]["assistant"])
    coach = s.issue_token(demo.PERSON, info["agents"]["running"])
    assert len(c.get("/api/checkin", headers={"Authorization": f"Bearer {owner}"}).json()["questions"]) == checkin.MAX_QUESTIONS
    assert c.get("/api/checkin", headers={"Authorization": f"Bearer {coach}"}).status_code == 403


def test_a_failed_save_tells_the_chat_why(natalie, monkeypatch):
    s, _ = natalie

    def no_model(*a, **k):
        raise RuntimeError("no model")

    monkeypatch.setattr(ingest, "capture", no_model)
    monkeypatch.setattr("remembrane.server.llm", lambda: None)
    c = TestClient(build(s, today=TODAY))
    c.post("/signin", data={"email": demo.EMAIL, "password": demo.PASSWORD})
    r = c.post("/checkin", data={"q0": "Still tired?", "a0": "Yes."}, headers={"Accept": "application/json"})
    assert r.status_code == 503 and r.json() == {"error": "no model"}


# --- Sources and Approvals (same demo account) -------------------------------------------------------------------------
def _natalie_client(s):
    c = TestClient(build(s, today=TODAY))
    c.post("/signin", data={"email": demo.EMAIL, "password": demo.PASSWORD})
    return c


def test_sources_name_where_the_clinic_record_came_from_and_list_newest_conversations_first(natalie):
    s, _ = natalie
    page = _natalie_client(s).get("/sources").text
    record = page[page.index('data-testid="clinic-record"'):]
    assert "Cedar Fork OB/GYN" in record and "synthetic" in record and "export date not in the file" in record
    assert "entries dated 20 Sep 2014" in record
    days = [d for d in __import__("re").findall(r"· (\d{1,2} \w{3} \d{4}) · \d+ turns kept", page)]
    import datetime as dt
    parsed = [dt.datetime.strptime(d, "%d %b %Y") for d in days]
    assert parsed and parsed == sorted(parsed, reverse=True)


def test_an_import_records_what_the_bundle_says_about_its_source():
    from remembrane import ehr
    b = {"resourceType": "Bundle", "timestamp": "2026-10-30T08:00:00Z", "entry": [
        {"resource": {"resourceType": "Organization", "id": "o1", "name": "Oak Clinic"}},
        {"resource": {"resourceType": "Condition", "id": "c1", "onsetDateTime": "2020-01-02"}},
        {"resource": {"resourceType": "Observation", "id": "x1", "effectiveDateTime": "2026-10-01T09:00:00Z"}}]}
    assert ehr.provenance(b, "Sent by my agent") == {"from": ["Sent by my agent", "Oak Clinic"], "exported": "2026-10-30",
                                                     "first_entry": "2020-01-02", "last_entry": "2026-10-01"}


def test_a_decided_approval_leaves_approvals_and_is_logged_in_the_inbox(natalie):
    s, _ = natalie
    c = _natalie_client(s)
    aid = s.db.execute("SELECT id FROM approval_requests WHERE status = 'pending'").fetchone()[0]
    r = c.post(f"/approvals/{aid}", data={"decision": "approve", "confirm": "1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/inbox"
    assert 'data-testid="approvals-empty"' in c.get("/approvals").text
    inbox = c.get("/inbox").text
    assert "You approved StrideLab gait clinic booking assistant under" in inbox
    waiting = s.db.execute("SELECT acknowledged FROM notices WHERE type = 'approval.waiting'").fetchone()[0]
    assert waiting is not None                                    # the wait is over, also for the person's agent


def test_a_still_going_answer_joins_the_quiet_item_its_question_was_about(natalie):
    """Capture's quiet-item rule (a recurrence is a new item unless the person links it) is met by answering the
    check-in question about that item; nothing else changes."""
    from remembrane import capture
    s, _ = natalie
    q = checkin.questions(s, demo.PERSON, TODAY)[0]
    item = s.item(q["item"])
    turns = [capture.Turn("m1", "assistant", q["text"], TODAY), capture.Turn("m2", "user", "Yes, still tired", TODAY)]
    m = {"state": "present", "evidence": [{"message_id": "m2", "quote": "still tired"}]}
    plain = capture.Context(s, capture.Conversation(demo.PERSON, "c", turns), {item["id"]})
    assert "went quiet" in capture.identity_problem(m, item, plain)
    linked = capture.Context(s, capture.Conversation(demo.PERSON, "c", turns, asked_about={"m2": item["id"]}),
                             {item["id"]})
    assert capture.identity_problem(m, item, linked) is None
    other = capture.Context(s, capture.Conversation(demo.PERSON, "c", turns, asked_about={"m2": "it_other"}),
                            {item["id"]})
    assert "went quiet" in capture.identity_problem(m, item, other)


def test_the_check_in_hands_capture_only_the_persons_own_items(natalie, monkeypatch):
    s, _ = natalie
    seen = {}
    monkeypatch.setattr(ingest, "capture", lambda raw, *a, **k: seen.update(k) or {"status": "captured"})
    q = checkin.questions(s, demo.PERSON, TODAY)[0]
    checkin.run(s, demo.PERSON, [{"question": q["text"], "answer": "still", "item": q["item"]},
                                 {"question": "x", "answer": "y", "item": "it_not_hers"}], TODAY, None, None)
    assert seen["asked_about"] == {"m2": q["item"]}


def test_the_record_keeper_is_on_every_page_behind_the_header_button(natalie):
    s, _ = natalie
    c = _natalie_client(s)
    for path in ("/home", "/health", "/agents", "/sources"):
        page = c.get(path).text
        assert 'data-testid="keeper-toggle"' in page and 'id="keeper"' in page and 'id="checkin-data"' in page, path
    assert 'class="kp-dot"' in c.get("/home").text           # questions are waiting
    assert "data-open-keeper" in c.get("/home").text


def test_news_after_an_expected_end_restarts_the_window():
    """"Are you still taking cephalexin?" / "Yes" after a ten-day course: ongoing again, not "needs an update"."""
    from remembrane.status import derive
    it = {"kind": "medication", "timescale": "weeks"}
    course = {"state": "present", "date": "2026-10-03", "expected_end": "2026-10-12", "asserted_by": "patient",
              "said_on": "2026-10-03", "seq": 1}
    still = {"state": "present", "date": "2026-12-01", "asserted_by": "patient", "said_on": "2026-12-01", "seq": 2}
    assert derive(it, [course], "2026-12-01").status == "status unknown"
    assert derive(it, [course, still], "2026-12-01").status == "active"
    assert derive(it, [course, still], "2027-02-01").status == "status unknown"     # the window runs out again


def test_a_serving_call_log_is_kept_apart_from_the_evaluations(monkeypatch, tmp_path):
    from remembrane import config
    monkeypatch.delenv("REMEMBRANE_CALL_LOG", raising=False)
    assert config.call_log() == config.LLM_CALL_LOG                        # the evaluation's record by default
    monkeypatch.setenv("REMEMBRANE_CALL_LOG", str(tmp_path / "llm_calls.jsonl"))
    assert config.call_log() == tmp_path / "llm_calls.jsonl"
