import datetime as dt

from schedule_hub.model import Store


def test_occurrences_weekly_with_until(store):
    occ = store.occurrences(dt.date(2027, 6, 21), dt.date(2027, 7, 4))
    assert [o["date"] for o in occ if o["series"] == "dance"] == ["2027-06-27"]


def test_cancel_and_move(store):
    store.put_change({"series": "youth", "date": "2026-12-16", "kind": "cancel"})
    store.put_change({"series": "chamber", "date": "2026-12-18", "kind": "move", "new_date": "2026-12-21",
                      "new_start": "15:00", "new_end": "17:00"})
    week = store.occurrences(dt.date(2026, 12, 14), dt.date(2026, 12, 20))
    assert [o["status"] for o in week if o["series"] == "youth"] == ["cancelled"]
    assert not [o for o in week if o["series"] == "chamber"]  # moved out of the week
    nxt = store.occurrences(dt.date(2026, 12, 21), dt.date(2026, 12, 27))
    moved = [o for o in nxt if o["series"] == "chamber" and o["status"] == "moved"]
    assert moved[0]["date"] == "2026-12-21" and moved[0]["start"] == "15:00"


def test_one_change_per_occurrence_and_persistence(store, tmp_path):
    store.put_change({"series": "youth", "date": "2026-12-16", "kind": "cancel"})
    store.put_change({"series": "youth", "date": "2026-12-16", "kind": "move", "new_date": "2026-12-17"})
    assert len(store.changes) == 1
    again = Store(store.path)
    assert len(again.series) == 3 and list(again.changes.values())[0].kind == "move"


def test_delete_series_drops_its_changes(store):
    store.put_change({"series": "youth", "date": "2026-12-16", "kind": "cancel"})
    store.delete_series("youth")
    assert "youth" not in store.series and not store.changes


def test_first_snaps_to_a_series_day(store):
    s = store.put_series({"title": "Band", "first": "2026-11-30", "start": "19:00", "end": "21:00", "days": ["FR"]})
    assert s.first == "2026-12-04"
