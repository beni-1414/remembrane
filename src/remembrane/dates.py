"""Deterministic dates from the person's own time phrase (docs/CAPTURE.md §6.6, ONTOLOGY `date_text`).

The model copies the phrase ("since Tuesday", "about a month ago", "a ten-day supply, started yesterday") and never
computes a date. This module turns the phrase and the day it was said into a date. A vague phrase ("years ago", "a
while back") gives no date; the phrase is kept either way.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass

_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
        "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14, "a couple of": 2, "couple of": 2,
        "a couple": 2, "a few": 3, "few": 3}
_NUMRE = (r"(\d+|a couple of|couple of|a couple|a few|few|an|a|one|two|three|four|five|six|seven|eight|nine|ten|eleven"
          r"|twelve|fourteen)")
_SPAN = {"day": 1, "week": 7, "month": 30, "year": 365}
_WEEKDAYS = [d.lower() for d in calendar.day_name]
_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
_MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
_MONTHRE = "|".join(sorted(_MONTHS, key=len, reverse=True))

_APPROX = ("about", "around", "roughly", "nearly", "almost")
_VAGUE = re.compile(r"\b((many|some|several)\s+)?(years|months|weeks|ages)\s+ago\b|\ba\s+(while|long time)(\s+ago|\s+back)?\b"
                    r"|\blong ago\b|\bsome time ago\b|\brecently\b|\blately\b|\bthe other day\b|\bin the past\b"
                    r"|\bfor (years|months|ages|a while|a long time)\b|\bsince (childhood|i was a kid|forever)\b"
                    r"|\bas a (child|kid)\b|\bin childhood\b|\bat some point\b")


@dataclass(frozen=True)
class Resolved:
    date: str | None          # ISO day, or None when the phrase gives no date
    expected_end: str | None  # from a stated supply or course length
    vague: bool               # a phrase was given but is too vague to date
    length_days: int | None = None   # the stated length, when there is one
    exact: bool = False       # the phrase named one day ("yesterday", "on the 3rd"), not a span ("this week")


def _n(word: str) -> int:
    return int(word) if word.isdigit() else _NUM[word]


def _day_of_month(said: dt.date, day: int, future: bool) -> dt.date | None:
    try:
        d = said.replace(day=day)
    except ValueError:
        return None
    if future and d < said:
        nxt = (said.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        d = nxt.replace(day=min(day, calendar.monthrange(nxt.year, nxt.month)[1]))
    elif not future and d > said:
        prv = said.replace(day=1) - dt.timedelta(days=1)
        d = prv.replace(day=min(day, calendar.monthrange(prv.year, prv.month)[1]))
    return d


def _find(t: str, said: dt.date, future: bool) -> tuple[dt.date | None, bool]:
    """The first datable expression anywhere in the phrase, and whether it names one day."""
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        return dt.date(int(m[1]), int(m[2]), int(m[3])), True
    if re.search(r"\b(today|tonight|this (morning|afternoon|evening)|right now|now)\b", t):
        return said, True
    if re.search(r"\b(yesterday|last night)\b", t):
        return said - dt.timedelta(days=1), True
    if re.search(r"\btomorrow\b", t):
        return said + dt.timedelta(days=1), True
    if m := re.search(r"\b(?:about |around |roughly |nearly |almost )?" + _NUMRE + r"\s+(day|week|month|year)s?\s+ago\b", t):
        return said - dt.timedelta(days=_n(m[1]) * _SPAN[m[2]]), m[2] == "day" and not m[0].startswith(_APPROX)
    if m := re.search(r"\bin\s+" + _NUMRE + r"\s+(day|week|month|year)s?\b", t):
        return said + dt.timedelta(days=_n(m[1]) * _SPAN[m[2]]), m[2] == "day"
    if m := re.search(r"\b(last|next|this)\s+(week|month|year)\b", t):
        sign = {"last": -1, "next": 1, "this": 0}[m[1]]
        return said + dt.timedelta(days=sign * _SPAN[m[2]]), False
    if re.search(r"\b(the|this|last)\s+weekend\b", t):   # the most recent Saturday (the coming one if planned)
        delta = (5 - said.weekday()) % 7
        return (said + dt.timedelta(days=delta or 7) if future else said - dt.timedelta(days=(said.weekday() - 5) % 7 or 7)), False
    if m := re.search(r"\b(?:(last|next|this|on|since)\s+)?(" + "|".join(_WEEKDAYS) + r")\b", t):
        target = _WEEKDAYS.index(m[2])
        ahead = m[1] in ("next", "this") and future or (m[1] in (None, "on") and future)
        if ahead:
            return said + dt.timedelta(days=(target - said.weekday()) % 7 or 7), m[1] != "since"
        return said - dt.timedelta(days=(said.weekday() - target) % 7 or 7), True
    if m := re.search(r"\b(?:on\s+)?the\s+(\d{1,2})(?:st|nd|rd|th)\b", t):
        return _day_of_month(said, int(m[1]), future), True
    if m := re.search(r"\b(" + _MONTHRE + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b", t):
        try:
            d = dt.date(int(m[3]) if m[3] else said.year, _MONTHS[m[1]], int(m[2]))
        except ValueError:
            return None, False
        if not m[3] and not future and d > said:
            d = d.replace(year=d.year - 1)
        return d, True
    if m := re.search(r"\b(?:in\s+)?(" + _MONTHRE + r")\.?\s+(\d{4})\b", t):
        return dt.date(int(m[2]), _MONTHS[m[1]], 1), False
    if m := re.search(r"\b(?:in|since)\s+(\d{4})\b", t):
        return dt.date(int(m[1]), 1, 1), False
    return None, False


def _supply_days(t: str) -> int | None:
    if m := re.search(_NUMRE + r"[- ]days?\s+(supply|course)", t):
        return _n(m[1])
    if m := re.search(r"\bfor\s+" + _NUMRE + r"\s+(day|week)s\b", t):
        return _n(m[1]) * _SPAN[m[2]]
    return None


def resolve(date_text: str | None, said_on: str, planned: bool = False) -> Resolved:
    """Resolve the person's time phrase against the day it was said. `planned` prefers future readings ("on the
    3rd" for a booked scan)."""
    said = dt.date.fromisoformat(said_on[:10])
    t = re.sub(r"\s+", " ", (date_text or "").lower()).strip()
    if not t:
        return Resolved(None, None, False)
    d, exact = _find(t, said, planned)
    end = None
    if (days := _supply_days(t)) is not None:
        start = d or said
        end = (start + dt.timedelta(days=days - 1)).isoformat()
    if d is None:
        return Resolved(None, end, bool(_VAGUE.search(t)) or end is None, days)
    if d > said and not planned:
        d = None   # a past event can't be dated after the day it was said; leave it unknown rather than guess
    return Resolved(d.isoformat() if d else None, end, d is None, days, exact and d is not None)
