"""Derived status (docs/CAPTURE.md §9; ONTOLOGY rules 6.12, 8). Computed from an item's mentions at read time,
never stored.

Statuses: active · status unknown · resolved (stopped, for medications and lifestyle) · absent · contested ·
planned · recorded (kinds that don't persist: measurements, exposures, a care event that happened).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, replace

from remembrane import vocab


@dataclass(frozen=True)
class Status:
    status: str
    last_news: str | None           # ISO day of the latest news, if known
    overdue_plan: bool = False      # a planned mention whose date has passed, never confirmed
    latest: str | None = None       # the latest stated value or dose, with its day ("6.8 % on 2026-10-29")


def news_day(m: dict) -> str | None:
    """When a mention is news from: the day it was said if it was ongoing (it held until then), else its date."""
    said = next((e["said_on"] for e in m.get("evidence") or [] if e.get("said_on")), None)
    if m.get("ongoing") and said:
        return said[:10]
    return (m.get("date") or said or (m.get("created_at") or "")[:10] or None)


def _ordered(mentions: list[dict]) -> list[dict]:
    # same day: the order written (`seq`, the store's row order), so an ending recorded after a start sorts after it
    return sorted(mentions, key=lambda m: (news_day(m) or "", m.get("seq") or 0, m.get("created_at") or "",
                                           m.get("id") or ""))


def _trust(m: dict) -> int:
    return vocab.TRUST.get(m.get("asserted_by"), 0)


def _contested(ms: list[dict], removing: dict) -> bool:
    """Rule 6.12: a removing mention can't override an earlier `present` from a more trusted source, unless a later
    mention from a source at least as trusted as that `present` settled it."""
    idx = ms.index(removing)
    trusted = [i for i, m in enumerate(ms[:idx]) if m["state"] == "present" and _trust(m) > _trust(removing)]
    if not trusted:
        return False
    p = trusted[-1]
    return not any(_trust(m) >= _trust(ms[p]) for m in ms[p + 1:idx])


def _ended_word(kind: str) -> str:
    return "stopped" if kind in ("medication", "lifestyle") else "resolved"


def latest_reading(mentions: list[dict], as_of: str) -> str | None:
    """The latest value (measurements) or dose (medications) that was stated, with its day."""
    ms = [m for m in _ordered(mentions) if (m.get("value") or m.get("dose")) and (news_day(m) or as_of) <= as_of]
    if not ms:
        return None
    m = ms[-1]
    what = m.get("dose") or " ".join(x for x in (m.get("value"), m.get("unit")) if x)
    return f"{what} on {news_day(m)}" if news_day(m) else what


def derive(item: dict, mentions: list[dict], as_of: str) -> Status:
    return replace(_derive(item, mentions, as_of), latest=latest_reading(mentions, as_of))


def _derive(item: dict, mentions: list[dict], as_of: str) -> Status:
    today = dt.date.fromisoformat(as_of[:10])
    ms = [m for m in _ordered(mentions) if (news_day(m) or as_of) <= as_of or m["state"] == "planned"]
    if not ms:
        return Status("absent", None)
    kind = item["kind"]
    states = {m["state"] for m in ms}
    if states == {"absent"}:
        return Status("absent", news_day(ms[-1]))

    planned = [m for m in ms if m["state"] == "planned"]
    real = [m for m in ms if m["state"] != "planned"]
    if not real:
        p = planned[-1]
        overdue = bool(p.get("date")) and p["date"] < as_of
        return Status("planned", news_day(p), overdue_plan=overdue)

    # a model-made mention never removes anything
    effective = [m for m in real if not (m["state"] in vocab.REMOVING_STATES and m.get("asserted_by") == "model")]
    if not effective:
        return Status("absent", news_day(real[-1]))
    latest = effective[-1]
    last_news = news_day(latest)

    if latest["state"] in vocab.REMOVING_STATES and _contested(effective, latest):
        return Status("contested", last_news)
    if latest["state"] == "ended":
        return Status(_ended_word(kind), last_news)
    if latest["state"] == "absent":
        # absent never ends an item: the status follows the last mention that wasn't a negative
        rest = [m for m in effective if m["state"] != "absent"]
        if not rest:
            return Status("absent", last_news)
        latest = rest[-1]
        if latest["state"] == "ended":
            return Status(_ended_word(kind), last_news)

    if kind not in vocab.STALE_KINDS and kind not in ("allergy", "family_history"):
        return Status("recorded", last_news)
    timescale = item.get("timescale") or vocab.DEFAULT_TIMESCALE.get(kind, "weeks")
    if timescale == "chronic":
        return Status("active", last_news)
    end = max((m["expected_end"] for m in effective if m.get("expected_end")), default=None)
    if end and (last_news or "") <= end:       # news after the expected end ("still taking it") restarts the window
        return Status("active" if as_of <= end else "status unknown", last_news)
    window = vocab.WINDOW_DAYS[timescale]
    news = dt.date.fromisoformat(last_news or as_of)   # an absent or possible mention counts as news too (rule 8)
    return Status("active" if (today - news).days <= window else "status unknown", last_news)
