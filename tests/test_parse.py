from conftest import TODAY

from schedule_hub.parse import parse


def p(text, store):
    return parse(text, store, TODAY)


def only_action(res):
    assert res["ok"], res
    assert "choices" not in res, res
    (a,) = res["actions"]
    return a


# ---------------------------------------------------------------- add
def test_add_recurring_with_range_snaps_to_first_weekday(store):
    res = p("new thing: dance classes on Sundays 18:00–19:30, from 4 January to 28 June 2027", store)
    s = only_action(res)["series"]
    assert s["title"] == "Dance classes"
    assert s["days"] == ["SU"]
    assert (s["start"], s["end"]) == ("18:00", "19:30")
    assert s["first"] == "2027-01-10"  # 4 Jan 2027 is a Monday
    assert s["until"] == "2027-06-28"
    assert any("isn't a Sunday" in w for w in res["warnings"])
    assert any("already have" in w for w in res["warnings"])  # dance classes exist


def test_add_two_days_until_end_of_month_with_location(store):
    res = p("orchestra rehearsal every Tuesday and Thursday 16:30 to 18:00 in the music room until end of May", store)
    s = only_action(res)["series"]
    assert s["title"] == "Orchestra rehearsal"
    assert s["days"] == ["TU", "TH"]
    assert s["first"] == "2026-12-15"
    assert s["until"] == "2027-05-31"
    assert s["location"] == "music room"


def test_add_one_off_on_date(store):
    s = only_action(p("Competition on 18 Dec 8:00-15:00", store))["series"]
    assert (s["title"], s["first"], s["days"], s["start"]) == ("Competition", "2026-12-18", [], "08:00")


def test_add_one_off_czech_date_and_pm(store):
    s = only_action(p("concert 9.1. 7pm-9pm", store))["series"]
    assert (s["first"], s["start"], s["end"]) == ("2027-01-09", "19:00", "21:00")


def test_add_with_typos(store):
    res = p("band practise evry thrusday 19:00-21:00", store)
    s = only_action(res)["series"]
    assert s["days"] == ["TH"] and s["title"] == "Band practise"
    assert ["thrusday", "thursday"] in res["fixes"]


def test_add_without_time_is_an_error(store):
    res = p("dance on sundays", store)
    assert not res["ok"] and "time" in res["error"]


# ---------------------------------------------------------------- move
def test_move_next_week_instead_of_friday_picks_the_friday_orchestra(store):
    res = p("next week, instead of friday, we have orchestra on thrusday", store)
    c = only_action(res)["change"]
    assert c["series"] == "chamber"
    assert (c["date"], c["new_date"]) == ("2026-12-25", "2026-12-24")
    assert (c["new_start"], c["new_end"]) == ("16:00", "18:00")
    assert ["thrusday", "thursday"] in res["fixes"]
    assert "Fri" in res["summary"]  # label shows which orchestra


def test_move_wednesday_one(store):
    c = only_action(p("orchestra moved from wednesday to tuesday this week", store))["change"]
    assert (c["series"], c["date"], c["new_date"]) == ("youth", "2026-12-16", "2026-12-15")


def test_move_with_new_time(store):
    c = only_action(p("instead of friday the chamber orchestra is on thursday at 15:00", store))["change"]
    assert (c["date"], c["new_date"], c["new_start"], c["new_end"]) == ("2026-12-18", "2026-12-17", "15:00", "17:00")


def test_move_without_source_day_is_ambiguous_between_orchestras(store):
    res = p("next week orchestra is on thursday instead", store)
    assert res["ok"] and len(res["choices"]) == 2
    series = {c["actions"][0]["change"]["series"] for c in res["choices"]}
    assert series == {"youth", "chamber"}


def test_move_unknown_event(store):
    res = p("instead of friday, football is on thursday", store)
    assert not res["ok"] and "football" in res["error"]


# ---------------------------------------------------------------- cancel
def test_cancel_this_friday(store):
    c = only_action(p("no orchestra this friday", store))["change"]
    assert (c["series"], c["date"], c["kind"]) == ("chamber", "2026-12-18", "cancel")


def test_cancel_with_typos_next_week(store):
    res = p("orchesta on wenesday is canceled next week", store)
    c = only_action(res)["change"]
    assert (c["series"], c["date"]) == ("youth", "2026-12-23")


def test_cancel_whole_week_ambiguous_offers_all(store):
    res = p("no orchestra next week", store)
    assert len(res["choices"]) == 3  # youth, chamber, both
    assert len(res["choices"][-1]["actions"]) == 2


def test_cancel_dance_next_week(store):
    c = only_action(p("dance is cancelled next week", store))["change"]
    assert (c["series"], c["date"]) == ("dance", "2026-12-27")


# ---------------------------------------------------------------- applying
def test_apply_move_then_occurrences(store):
    res = p("next week, instead of friday, we have orchestra on thursday", store)
    store.apply(res["actions"])
    import datetime as dt
    occ = store.occurrences(dt.date(2026, 12, 21), dt.date(2026, 12, 27))
    chamber = [o for o in occ if o["series"] == "chamber"]
    assert len(chamber) == 1 and chamber[0]["date"] == "2026-12-24" and chamber[0]["status"] == "moved"


def test_cancel_label_shows_where_a_moved_one_is(store):
    store.put_change({"series": "chamber", "date": "2026-12-25", "kind": "move", "new_date": "2026-12-24"})
    res = p("no chamber orchestra next week", store)
    assert "Thu 24 Dec 2026 (moved from Fri 25 Dec 2026)" in res["summary"]
