from remembrane.dates import resolve

SAID = "2026-05-14"   # a Thursday


def test_relative_phrases_resolve_against_the_day_said():
    assert resolve("yesterday", SAID).date == "2026-05-13"
    assert resolve("since Tuesday", SAID).date == "2026-05-12"
    assert resolve("about a month ago", SAID).date == "2026-04-14"
    assert resolve("since the weekend", SAID).date == "2026-05-09"
    assert resolve("in March 2025", SAID).date == "2025-03-01"


def test_vague_phrases_give_no_date_and_are_flagged():
    for p in ("years ago", "a while back", "recently", "ever since I started taking 800"):
        r = resolve(p, SAID)
        assert r.date is None and r.vague


def test_planned_prefers_the_future():
    assert resolve("on the 3rd", SAID, planned=True).date == "2026-06-03"
    assert resolve("on the 3rd", SAID).date == "2026-05-03"


def test_a_supply_gives_an_expected_end():
    r = resolve("a ten-day supply, started yesterday", SAID)
    assert (r.date, r.expected_end) == ("2026-05-13", "2026-05-22")


def test_a_past_event_is_never_dated_after_the_day_it_was_said():
    assert resolve("tomorrow", SAID).date is None


def test_the_resolver_says_whether_the_phrase_named_one_day():
    said = "2026-10-02"
    assert resolve("yesterday", said).exact and resolve("on Tuesday", said).exact and resolve("3 days ago", said).exact
    assert not resolve("this week", said).exact and not resolve("last month", said).exact
    assert not resolve("about 3 days ago", said).exact and not resolve("in March 2026", said).exact
    assert not resolve("years ago", said).exact
