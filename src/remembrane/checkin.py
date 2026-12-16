"""The check-in (docs/PORTAL.md, "The record keeper"): a few short questions about loose ends in a person's memory,
and their answers captured like any other conversation.

Questions come from the record alone (no model): problems, medicines and habits that went quiet past their window. Only items with news in the last year are asked about, since those are
the ones capture can attach an answer to (CAPTURE §5, candidates). Items where the clinic record and the person's
words disagree are not asked about: the person's answer can't settle them, only a later clinic record can (ONTOLOGY
rule 6.12), so asking would change nothing the person can see. Plans whose date passed are not asked about either,
until the ontology can record that a planned visit didn't happen (a care event is only `planned` or `present`).

The answers are a conversation (the agent's questions, the person's answers) sent through the ordinary capture:
nothing here changes what capture records or how. An agent's question is context; the person's answer is the
evidence (ONTOLOGY rule 9), which is how "Are you still taking the metformin?" / "Nope" ends the metformin.
"""

from __future__ import annotations

import datetime as dt

from remembrane import render, status, vocab

MAX_QUESTIONS = 3
LOOKBACK_DAYS = 365
SOURCE_APP = "Remembrane check-in"


def _said_by_person(ms: list[dict]) -> bool:
    return any(m.get("asserted_by") != "clinician" for m in ms)


def _inline(title: str) -> str:
    """A title as it reads mid-sentence: "Body aches" -> "body aches", acronyms ("UTI") kept."""
    return title[0].lower() + title[1:] if title[:2].istitle() or (len(title) > 1 and title[1].islower()) else title


def _text(it: dict, st: status.Status, ms: list[dict]) -> str:
    title, day = _inline(it["title"]), render.day(st.last_news) if st.last_news else None
    mine = _said_by_person(ms)
    if it["kind"] == "medication":
        return f"Are you still taking {title}? The last I heard was on {day}."
    if it["kind"] == "lifestyle":
        return (f"On {day} you mentioned {title}. " if mine else f"Your record lists {title}. ") + "Is that still the case?"
    return ((f"On {day} you mentioned {title}. " if mine else f"Your record lists {title}, last noted on {day}. ")
            + "Is it still going on, or has it ended?")


def questions(store, person: str, as_of: str, limit: int = MAX_QUESTIONS) -> list[dict]:
    """The check-in's questions: what went quiet, most recent news first."""
    since = (dt.date.fromisoformat(as_of[:10]) - dt.timedelta(days=LOOKBACK_DAYS)).isoformat()
    found = []
    for it in store.items(person):
        ms = store.mentions(it["id"])
        st = status.derive(it, ms, as_of)
        if (st.last_news or "") < since:
            continue
        if st.status == "status unknown" and it["kind"] in vocab.STALE_KINDS:
            found.append((st.last_news or "", it, st, ms))
    found.sort(key=lambda x: x[0], reverse=True)
    return [{"item": it["id"], "title": it["title"], "topic": _inline(it["title"]), "about": "no news",
             "last_news": st.last_news, "text": _text(it, st, ms)} for _, it, st, ms in found[:limit]]


def conversation(person: str, answers: list[dict], as_of: str, now: str | None = None) -> dict:
    """The check-in as a conversation for capture: each question as the agent's turn, each answer as the person's.
    Skipped questions (no answer) are left out. Each answer that came with its question's item is noted in
    `asked_about` (answer message id -> item), which capture uses to link the answer to that item."""
    now = now or dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
    msgs, asked = [], {}
    for a in answers:
        q, ans = (a.get("question") or "").strip(), (a.get("answer") or "").strip()
        if not q or not ans:
            continue
        n = len(msgs)
        msgs += [{"id": f"m{n + 1}", "role": "assistant", "content": q, "timestamp": as_of},
                 {"id": f"m{n + 2}", "role": "user", "content": ans, "timestamp": as_of}]
        if a.get("item"):
            asked[f"m{n + 2}"] = a["item"]
    return {"id": f"checkin_{person}_{now}", "date": as_of, "source_app": SOURCE_APP, "messages": msgs,
            "asked_about": asked}


def run(store, person: str, answers: list[dict], as_of: str, llm, gate, captured_through: str | None = None) -> dict:
    """Capture a check-in's answers. Returns the capture's status and the items its answers touched."""
    from remembrane import ingest
    conv = conversation(person, answers, as_of)
    if not conv["messages"]:
        return {"status": "nothing to save", "conversation": None, "items": []}
    asked = {mid: it for mid, it in conv.pop("asked_about").items()
             if (store.item(it) or {}).get("person") == person}       # only the person's own items
    rec = ingest.capture(conv, person, store, llm, gate, captured_through=captured_through, asked_about=asked)
    return {"status": rec["status"], "conversation": conv["id"], "items": touched(store, person, conv["id"])}


def touched(store, person: str, conv_id: str) -> list[dict]:
    """The items a captured conversation wrote to, with whether each was new."""
    rows = store.db.execute(
        "SELECT DISTINCT i.id, i.title, (SELECT MIN(rowid) FROM mentions WHERE item = i.id) = MIN(m.rowid) AS new "
        "FROM mentions m JOIN items i ON i.id = m.item WHERE i.person = ? AND m.conversation = ? GROUP BY i.id",
        (person, conv_id)).fetchall()
    return [{"item": r["id"], "title": r["title"], "new": bool(r["new"])} for r in rows]
