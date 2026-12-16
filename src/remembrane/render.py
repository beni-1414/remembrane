"""How an item reads (docs/CONTEXT.md §8): plain, dated text from fixed shapes. No ids, codes, categories, trust levels
or match reasons; nothing about anything out of scope. One renderer for every path.
"""

from __future__ import annotations

import datetime as dt
import functools

from remembrane import dates, vocab

RECENT = 4                       # mentions shown before "+N earlier mentions since …"
_STATE = {"present": "", "absent": "not present", "possible": "possible", "ended": "resolved", "planned": "planned",
          "missed": "missed a dose"}
_STATE_BY_KIND = {("medication", "present"): "taking", ("medication", "ended"): "stopped",
                  ("lifestyle", "ended"): "stopped", ("care_event", "present"): "done", ("allergy", "absent"): "no allergy",
                  ("family_history", "absent"): "not in the family"}


def day(iso: str | None) -> str:
    if not iso:
        return "date unknown"
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.day} {d.strftime('%b')} {d.year}"


@functools.lru_cache(maxsize=1)
def _enc():
    import tiktoken
    return tiktoken.get_encoding("cl100k_base")


def tokens(text: str) -> int:
    return len(_enc().encode(text))


def _said_on(m: dict) -> str | None:
    return next((e["said_on"] for e in m.get("evidence") or [] if e.get("said_on")), None)


def _when(m: dict, owner: bool = True) -> str:
    """The mention's date; a span or a model's reading keeps the person's words (CONTEXT §8) for the owner. Others
    see the date marked approximate: the words can carry private life ("ever since she moved in with us")."""
    phrase = m.get("date_text")
    said = _said_on(m)
    if phrase and said and (m.get("date_by") == "model" or not dates.resolve(phrase, said[:10],
                                                                                m["state"] == "planned").exact):
        if not owner:
            return f"about {day(m['date'])}" if m.get("date") else f"{day(said)} · approximate date"
        return f'{day(said)} · said "{phrase}"'
    if m.get("date"):
        return day(m["date"])
    if m.get("ongoing") and said:
        return day(said)
    if said:
        return day(said) if m.get("asserted_by") == "clinician" else f"{day(said)} · no date given"
    return "date unknown"


def _source(m: dict, app: str | None) -> str:
    if m.get("asserted_by") == "clinician":
        return "clinical record"
    src = "patient" + (f" ({app})" if app else "")
    if m.get("reported_source"):
        src += f", reporting {m['reported_source']}"
    return src


def mention_line(item: dict, m: dict, app: str | None = None, owner: bool = False) -> str:
    parts = [_STATE_BY_KIND.get((item["kind"], m["state"]), _STATE.get(m["state"], m["state"]))]
    if m.get("dose"):
        parts.append(m["dose"])
    if m.get("value") not in (None, ""):
        parts.append(" ".join(x for x in (str(m["value"]), m.get("unit")) if x))
    if m.get("expected_end"):
        parts.append(f"until {day(m['expected_end'])}")
    if m.get("note"):
        parts.append(m["note"])
    said = "; ".join(p for p in parts if p) or m["state"]
    line = f"  {_when(m, owner)} · {_source(m, app if owner else None)}: {said}"     # which app: the owner's business only
    if owner:
        quotes = [e["quote"] for e in m.get("evidence") or [] if e.get("quote") and e.get("source") != "clinical record"]
        if quotes:
            line += " — " + " / ".join(f'"{q}"' for q in quotes)
    return line


def header(item: dict, st) -> str:
    if item["kind"] == "family_history":       # a relative's condition: never written as if it were the person's own
        who = item.get("relative") or "a relative"
        age = f", from age {item['onset_age']}" if item.get("onset_age") else ""
        neg = " (not in the family)" if st.status == "absent" else ""
        return f"Family history: {item['title']} in {who}{age}{neg}"
    if st.status == "recorded":           # measurements, done care events, exposures: the latest reading, if any
        if st.latest and " on " in st.latest:
            what, when = st.latest.rsplit(" on ", 1)
            return f"{item['title']} · latest {what} on {day(when)}"
        return f"{item['title']} · recorded · last news {day(st.last_news)}"
    word = "planned, not confirmed" if st.status == "planned" and st.overdue_plan else st.status
    return f"{item['title']} · {word} · last news {day(st.last_news)}"


def edge_line(edge: dict, titles: dict[str, str]) -> str:
    line = f"  {titles[edge['from_item']]} — {vocab.EDGE_WORDS[edge['type']]} — {titles[edge['to_item']]}"
    return line + (f' · note: "{edge["note"]}"' if edge.get("note") else "")


def item_text(item: dict, st, mentions: list[dict], edges: list[dict], titles: dict[str, str],
              apps: dict[str, str] | None = None, full_history: bool = False, owner: bool = False) -> str:
    """One item: header, its mentions (newest first, the latest few unless the whole history was asked for), then one
    line per edge in scope."""
    from remembrane import status as status_mod
    ms = list(reversed(status_mod._ordered(mentions)))
    shown = ms if full_history else ms[:RECENT]
    lines = [header(item, st)]
    lines += [mention_line(item, m, (apps or {}).get(m.get("conversation") or ""), owner) for m in shown]
    rest = ms[len(shown):]
    if rest:
        first = min((status_mod.news_day(m) or "9999" for m in rest))
        since = f" since {first[:4]}" if first != "9999" else ""
        lines.append(f"  +{len(rest)} earlier mention{'s' if len(rest) > 1 else ''}{since}")
    # the same relationship said several times is one line, its notes together
    merged: dict[tuple, dict] = {}
    for e in sorted(edges, key=lambda e: (e["type"], titles[e["from_item"]], titles[e["to_item"]], e.get("date") or "")):
        k = (e["from_item"], e["type"], e["to_item"])
        if k not in merged:
            merged[k] = {**e, "notes": []}
        if e.get("note") and e["note"] not in merged[k]["notes"]:
            merged[k]["notes"].append(e["note"])
    for e in merged.values():
        lines.append(edge_line({**e, "note": "; ".join(e["notes"]) or None}, titles))
    return "\n".join(lines)


def pointer(item: dict, question_number: int) -> str:
    return f"{item['title']} (with its history and links): see question {question_number}"
