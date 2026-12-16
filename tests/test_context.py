"""context() (CONTEXT §4–§12): plans can't widen scope, the safety card, sections, pointers, the budget in turns,
edge partners, the owner's whole record, refusal, determinism, the audit."""

from remembrane import context as ctx
from remembrane import policy
from tests.test_render import P, TODAY, scenario

INJURY = {"kinds": ["finding", "diagnosis"], "body_sites": ["lower_back"], "categories": ["cond_musculoskeletal"],
          "names": [], "window_days": None, "current_only": False, "full_history": False}
SENSITIVE = {**ctx.EMPTY_PLAN, "categories": ["cond_mental_health", "med_psychiatric"], "names": ["sertraline"]}
MEDS = {**ctx.EMPTY_PLAN, "kinds": ["medication"]}


def _ask(s, pid, plans, budget=None, as_of=TODAY):
    return ctx.context(s, P, pid, list(plans), as_of=as_of, budget=budget, requester="test", plans=plans)


def test_a_question_can_never_widen_what_a_requester_sees():
    s = scenario()
    r = _ask(s, "fitness", {"Is she on antidepressants?": SENSITIVE})
    assert "sertraline" not in r.text and "Depression" not in r.text
    assert "Nothing recorded matches this." in r.text


def test_the_safety_card_comes_once_first_and_is_never_cut():
    s = scenario()
    r = _ask(s, "refill", {"Current medicines?": MEDS, "Anything else?": dict(ctx.EMPTY_PLAN)}, budget=50)
    assert r.text.startswith("Safety card") and r.text.count("Safety card") == 1
    assert "sertraline · contested" in r.text.split("Question 1")[0]       # contested counts as current
    assert r.text.count("sertraline · contested") == 1                       # later: a pointer at most


def test_sections_follow_question_order_and_repeats_become_pointers():
    s = scenario()
    r = _ask(s, "fitness", {"Back problems?": INJURY, "Anything else?": dict(ctx.EMPTY_PLAN)})
    q1, q2 = r.text.split("Question 2:")
    assert "Back strain · active" in q1
    assert "Back strain · active" not in q2 and "Back strain (with its history and links): see question 1" in q2


def test_a_matched_item_brings_its_edge_partners():
    s = scenario()
    r = _ask(s, "fitness", {"Back problems?": INJURY})
    section = r.text.split("Question 1:")[1]
    assert "ibuprofen · status unknown" in section                          # taken for the back strain


def test_whole_items_only_and_later_questions_are_not_starved():
    s = scenario()
    plans = {"Back?": INJURY, "Medicines?": MEDS}
    full = _ask(s, "fitness", plans)
    small = _ask(s, "fitness", plans, budget=full.tokens - 40)
    assert small.tokens <= full.tokens - 40 + 10
    for block in small.text.split("\n\n"):
        assert block.splitlines()[0]                                        # no empty or cut blocks
    assert "Question 2: Medicines?" in small.text


def test_the_owner_gets_the_whole_record_with_their_words_when_it_fits():
    s = scenario()
    r = _ask(s, "owner", {"Anything?": dict(ctx.EMPTY_PLAN)})
    assert "Depression" in r.text and '"I stopped the sertraline in June"' in r.text
    assert "Question 1" not in r.text and r.audit["whole_record"]


def test_a_requester_with_no_health_purpose_gets_nothing():
    s = scenario()
    s.save_policy(P, {"id": "blocked", "class": "none", "categories": []})
    r = _ask(s, "blocked", {"Health status?": dict(ctx.EMPTY_PLAN)})
    assert r.text == "No health information is shared with this requester." and r.audit["refused"]


def test_same_request_same_response_and_nothing_after_the_request_date():
    s = scenario()
    plans = {"Anything?": dict(ctx.EMPTY_PLAN)}
    assert _ask(s, "fitness", plans).text == _ask(s, "fitness", plans).text
    early = _ask(s, "fitness", plans, as_of="2026-09-05")
    assert "still sore on stairs" not in early.text and "Running" not in early.text


def test_every_disclosure_is_logged_with_its_policy_version():
    s = scenario()
    _ask(s, "fitness", {"Back problems?": INJURY})
    (d,) = s.disclosures(P)
    assert d["policy"] == "fitness" and d["policy_version"] == 1 and d["requester"] == "test"
    assert any("body site" in " ".join(x["why"]) or "category" in " ".join(x["why"]) for x in d["detail"]["sections"])


def test_a_clinical_opt_out_shows_the_withheld_line_only():
    s = scenario()
    p = s.policy(P, "intake")
    s.save_policy(P, {**p, "sensitive": [g for g in policy.sensitive_list(p) if g != "mental_health"]})
    r = _ask(s, "intake", {"Anything?": dict(ctx.EMPTY_PLAN)})
    assert "Some information is withheld at the person's request." in r.text
    assert "Depression" not in r.text and "sertraline" not in r.text


def test_plans_are_cleaned_against_the_closed_lists():
    p = ctx.clean_plan({"kinds": ["finding", "vibes"], "body_sites": ["knee", "soul"], "categories": ["cond_x"],
                        "names": ["  Advil "], "window_days": 99999})
    assert p["kinds"] == ["finding"] and p["body_sites"] == ["knee"] and p["categories"] == []
    assert p["names"] == ["Advil"] and p["window_days"] is None


def test_whole_histories_when_they_fit_and_the_summary_line_when_they_dont():
    from tests.test_render import _m
    s = scenario()
    back = next(it["id"] for it in s.items(P) if it["title"] == "Back strain")
    for i, day in enumerate(["2026-09-03", "2026-09-05", "2026-09-07"]):
        _m(s, back, "present", day, conv="c-run", note=f"oldest detail {i}", quote=f"back note {i}")
    roomy = _ask(s, "fitness", {"Back problems?": INJURY})
    assert "earlier mention" not in roomy.text and "lifting a box" in roomy.text and roomy.audit["whole_histories"]
    tight = _ask(s, "fitness", {"Back problems?": INJURY}, budget=roomy.tokens - 30)
    assert "earlier mention" in tight.text and not tight.audit["whole_histories"]
