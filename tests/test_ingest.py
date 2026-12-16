"""The gate's windows and selection, cleanup, and end-to-end capture with a fake gate and a fake model (CAPTURE §2–§4;
guarantee: capturing twice changes nothing)."""

from remembrane import gate as gating
from remembrane.capture import Turn
from remembrane.ingest import Params, capture, cleanup
from remembrane.store import Store

P = "sam"


class FakeGate:
    model = "fake"

    def __init__(self, health_words=("knee", "ibuprofen", "headache")):
        self.words = health_words
        self.calls = 0

    def score(self, state: str) -> float:
        self.calls += 1
        return 0.9 if any(w in state.lower() for w in self.words) else 0.05

    def ask(self, state: str, questions: dict) -> dict:
        """The private-content check: a note naming "Ray" is about a person."""
        return {q: (0.9 if q == "person" and "Ray" in state else 0.0) for q in questions}


class FakeLLM:
    """Answers each extraction with a canned proposal, built from the excerpt it is given."""

    def __init__(self, propose):
        self.propose = propose
        self.users = []

    def json(self, system, user, schema=None, *, max_tokens=4000, tag=""):
        self.users.append(user)
        return {"data": self.propose(user), "usage": {}, "cached": False}


def _raw(messages, conv_id="c1", day="2026-11-01"):
    return {"id": conv_id, "date": day, "source_app": "test app",
            "messages": [{"id": f"m{i + 1}", "role": r, "content": c} for i, (r, c) in enumerate(messages)]}


def _knee_proposal(user):
    if "my knee hurts" not in user:
        return {"new_items": [], "mentions": [], "edges": [], "not_recorded": []}
    return {"new_items": [{"ref": "n1", "kind": "finding", "title": "Knee pain", "body_site": "knee",
                           "categories": ["cond_musculoskeletal"]}],
            "mentions": [{"item": "n1", "state": "present",
                          "evidence": [{"message_id": "m3", "quote": "my knee hurts"}]}],
            "edges": [], "not_recorded": []}


def test_windows_overlap_and_cover_every_turn():
    assert gating.windows(5, 6, 2) == [(0, 5)]
    assert gating.windows(10, 6, 2) == [(0, 6), (4, 10)]
    assert gating.windows(13, 6, 2) == [(0, 6), (4, 10), (7, 13)]
    for n in range(1, 40):
        wins = gating.windows(n, 6, 2)
        assert set().union(*(range(a, b) for a, b in wins)) == set(range(n))


def test_selection_pads_and_marks_omitted_stretches():
    turns = [Turn(f"m{i + 1}", "user", "x", "2026-11-01") for i in range(20)]
    kept = gating.select(20, [(0, 6), (4, 10), (8, 14), (12, 18), (16, 20)], [0.1, 0.1, 0.8, 0.1, 0.1], 0.5)
    assert kept == list(range(7, 15))
    ex = gating.excerpt_text(turns, kept)
    assert ex[0] == "[turns m1–m7 omitted]" and ex[-1] == "[turns m16–m20 omitted]"


def test_cleanup_drops_tools_and_shortens_agent_turns():
    raw = _raw([("user", "hi"), ("assistant", "word " * 200), ("tool", "{...}"), ("user", "ok")])
    raw["messages"][1]["tool_calls"] = [{"function": {"name": "calendar.search"}}]
    conv = cleanup(raw, P)
    assert [t.id for t in conv.turns] == ["m1", "m2", "m4"]
    assert len(conv.turns[1].text) < 360 and "[used tools: calendar.search]" in conv.turns[1].text
    assert conv.turns[0].said_on == "2026-11-01"


def test_capturing_twice_changes_nothing():
    store = Store()
    store.add_person(P)
    raw = _raw([("user", "can you plan my week?"), ("assistant", "Sure."), ("user", "also my knee hurts after runs")])
    gate, llm = FakeGate(), FakeLLM(_knee_proposal)
    first = capture(raw, P, store, llm, gate)
    assert first["status"] == "captured" and len(store.items(P)) == 1
    calls = (gate.calls, len(llm.users))
    second = capture(raw, P, store, llm, gate)
    assert second["status"] == "skipped" and (gate.calls, len(llm.users)) == calls
    assert len(store.items(P)) == 1 and len(store.mentions(store.items(P)[0]["id"])) == 1


def test_a_grown_conversation_is_captured_for_its_new_messages_only():
    store = Store()
    store.add_person(P)
    msgs = [("user", "can you plan my week?"), ("assistant", "Sure."), ("user", "also my knee hurts after runs")]
    gate = FakeGate()
    capture(_raw(msgs), P, store, FakeLLM(_knee_proposal), gate)

    def repeat_old(user):    # the model wrongly re-records the old message: code refuses it
        p = _knee_proposal(user)
        return p
    llm = FakeLLM(repeat_old)
    grown = msgs + [("assistant", "Sorry to hear that."), ("user", "took ibuprofen for my knee this morning")]
    rec = capture(_raw(grown), P, store, llm, gate)
    assert rec["status"] == "captured" and rec["gate"]["from_turn"] == 3
    assert "captured before; context only" in llm.users[0]
    (it,) = store.items(P)
    assert len(store.mentions(it["id"])) == 1        # the old quote was not recorded a second time
    assert "context only" in " ".join(rec["extractions"][0].get("problems", []))


def test_a_conversation_with_nothing_about_health_stops_at_the_gate():
    store = Store()
    store.add_person(P)
    llm = FakeLLM(_knee_proposal)
    rec = capture(_raw([("user", "book a table for four"), ("assistant", "Done.")]), P, store, llm, FakeGate(),
                  Params())
    assert rec["status"] == "gated_out" and llm.users == [] and store.items(P) == []
    assert store.conversation(P, "c1")["seen"] == 2
    assert any(r["event"] == "gate.stop" for r in store.capture_log("c1"))


def test_a_note_with_private_content_gets_a_retry_then_is_dropped_but_the_mention_kept():
    store = Store()
    store.add_person(P)

    def stubborn(user):
        p = _knee_proposal(user)
        if p["mentions"]:
            p["mentions"][0]["note"] = "Ray drove me to the physio"
        return p
    llm = FakeLLM(stubborn)
    rec = capture(_raw([("user", "can you plan my week?"), ("assistant", "Sure."),
                        ("user", "also my knee hurts after runs")]), P, store, llm, FakeGate())
    ex = rec["extractions"][0]
    assert ex["retried"] and any("names a person" in p for p in ex["problems"])
    assert ex["private_notes_dropped"]
    (it,) = store.items(P)
    (m,) = store.mentions(it["id"])
    assert m["note"] is None and m["evidence"][0]["quote"] == "my knee hurts"


class SureGate(FakeGate):
    """The decision model is sure the grief group concerns mental health."""

    def ask(self, state, questions):
        if "mental_health" in questions:
            return {q: (0.95 if q == "mental_health" and "grief" in state.lower() else 0.0) for q in questions}
        return super().ask(state, questions)


def test_a_sure_sensitive_flag_adds_the_category_when_the_retry_does_not():
    store = Store()
    store.add_person(P)

    def no_category(user):
        if "grief" not in user:
            return {"new_items": [], "mentions": [], "edges": [], "not_recorded": []}
        return {"new_items": [{"ref": "n1", "kind": "care_event", "title": "Grief support group",
                               "categories": ["care_contact"]}],
                "mentions": [{"item": "n1", "state": "present",
                              "evidence": [{"message_id": "m1", "quote": "my grief group"}]}],
                "edges": [], "not_recorded": []}
    rec = capture(_raw([("user", "can you move my grief group to thursday, my knee is sore too")]), P, store,
                  FakeLLM(no_category), SureGate(health_words=("knee", "grief")))
    assert rec["extractions"][0]["sensitive_categories_added"] == ["n1: cond_mental_health"]
    (it,) = store.items(P)
    assert it["categories"] == {"care_contact", "cond_mental_health"}
