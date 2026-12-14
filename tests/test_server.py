import json
import threading
import urllib.request

import pytest

from schedule_hub.server import make_server


@pytest.fixture
def url(store, monkeypatch):
    monkeypatch.setenv("SCHEDULE_TODAY", "2026-12-14")
    srv = make_server(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def call(url, method="GET", body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def test_page_is_served(url):
    with urllib.request.urlopen(url + "/") as r:
        assert b"Schedule hub" in r.read()


def test_parse_apply_and_week(url):
    res = call(url + "/api/parse", "POST", {"text": "next week, instead of friday, we have orchestra on thrusday"})
    assert res["ok"] and res["fixes"] == [["thrusday", "thursday"]]
    call(url + "/api/apply", "POST", {"actions": res["actions"]})
    week = call(url + "/api/week?start=2026-12-23")  # any day of the week works
    assert week["start"] == "2026-12-21"
    thu = next(d for d in week["days"] if d["date"] == "2026-12-24")
    assert [o["title"] for o in thu["items"]] == ["Chamber orchestra"]
    assert len(week["changes"]) == 1


def test_manual_series_and_change_and_undo(url):
    s = call(url + "/api/series", "POST", {"title": "Band", "first": "2026-12-15", "start": "19:00",
                                           "end": "21:00", "days": ["TU"]})
    c = call(url + "/api/change", "POST", {"series": s["id"], "date": "2026-12-15", "kind": "cancel"})
    week = call(url + "/api/week?start=2026-12-14")
    band = [o for d in week["days"] for o in d["items"] if o["series"] == s["id"]]
    assert band[0]["status"] == "cancelled"
    call(url + f"/api/change/{c['id']}", "DELETE")
    call(url + f"/api/series/{s['id']}", "DELETE")
    assert not [x for x in call(url + "/api/week")["series"] if x["id"] == s["id"]]


def test_sample_only_into_empty(url):
    with pytest.raises(urllib.error.HTTPError) as e:
        call(url + "/api/sample", "POST", {})
    assert e.value.code == 409
