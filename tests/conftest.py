import datetime as dt

import pytest

from schedule_hub.model import Store

TODAY = dt.date(2026, 12, 14)  # a Monday


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "schedule.json")
    s.put_series({"id": "youth", "title": "Youth orchestra", "first": "2026-09-02", "start": "17:00",
                  "end": "19:00", "days": ["WE"]})
    s.put_series({"id": "chamber", "title": "Chamber orchestra", "first": "2026-09-04", "start": "16:00",
                  "end": "18:00", "days": ["FR"]})
    s.put_series({"id": "dance", "title": "Dance classes", "first": "2026-09-06", "start": "18:00",
                  "end": "19:30", "days": ["SU"], "until": "2027-06-27"})
    return s
