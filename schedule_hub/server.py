"""sched serve: the web page + JSON API (stdlib only, localhost by default).

    GET    /                      the page
    GET    /api/week?start=DATE   7 days of occurrences + all series and changes
    POST   /api/parse   {text}    → proposal (nothing saved)
    POST   /api/apply   {actions} → saves what a proposal proposed (after the user confirmed)
    POST   /api/series  {...}     create / update a series (manual form)
    DELETE /api/series/ID
    POST   /api/change  {...}     cancel / move one occurrence (manual)
    DELETE /api/change/ID         undo that change
    POST   /api/sample            example data (only into an empty schedule)
"""

from __future__ import annotations

import datetime as dt
import json
import os
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .model import DAY_NAMES, Store, monday
from .parse import parse

PORT = 8793
WEB = Path(__file__).parent / "web"


def data_path() -> Path:
    return Path(os.environ.get("SCHEDULE_DATA", "~/.local/share/schedule-hub/schedule.json")).expanduser()


def today() -> dt.date:
    fake = os.environ.get("SCHEDULE_TODAY")  # for trying "next week" on another date
    return dt.date.fromisoformat(fake) if fake else dt.date.today()


SAMPLE = [
    {"title": "Youth orchestra", "days": ["WE"], "start": "17:00", "end": "19:00", "location": "music school"},
    {"title": "Chamber orchestra", "days": ["FR"], "start": "16:00", "end": "18:00"},
    {"title": "Dance classes", "days": ["SU"], "start": "18:00", "end": "19:30"},
]


def week(store: Store, start: dt.date) -> dict:
    occ = store.occurrences(start, start + dt.timedelta(days=6))
    days = []
    for i in range(7):
        day = start + dt.timedelta(days=i)
        days.append({"date": day.isoformat(), "name": DAY_NAMES[day.weekday()], "today": day == today(),
                     "items": [o for o in occ if o["date"] == day.isoformat()]})
    return {"today": today().isoformat(), "start": start.isoformat(), "days": days,
            "series": sorted((asdict(s) for s in store.series.values()), key=lambda s: s["title"].lower()),
            "changes": sorted((asdict(c) for c in store.changes.values()), key=lambda c: c["date"])}


class Handler(BaseHTTPRequestHandler):
    store: Store

    def log_message(self, *args):  # quiet
        pass

    def send(self, code: int, body, ctype="application/json; charset=utf-8"):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            return self.send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
        if url.path == "/api/week":
            q = parse_qs(url.query)
            start = dt.date.fromisoformat(q["start"][0]) if "start" in q else today()
            return self.send(200, week(self.store, monday(start)))
        self.send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self.body()
            if path == "/api/parse":
                return self.send(200, parse(data.get("text", ""), self.store, today()))
            if path == "/api/apply":
                return self.send(200, {"ok": True, "ids": self.store.apply(data["actions"])})
            if path == "/api/series":
                return self.send(200, asdict(self.store.put_series(data)))
            if path == "/api/change":
                return self.send(200, asdict(self.store.put_change(data)))
            if path == "/api/sample":
                if self.store.series:
                    return self.send(409, {"error": "The schedule isn't empty."})
                first = monday(today()) - dt.timedelta(days=14)
                for s in SAMPLE:
                    self.store.put_series({**s, "first": first.isoformat()})
                return self.send(200, {"ok": True})
        except (KeyError, TypeError, ValueError) as e:
            return self.send(400, {"error": str(e)})
        self.send(404, {"error": "not found"})

    def do_DELETE(self):
        parts = urlparse(self.path).path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "series"]:
            self.store.delete_series(parts[2])
            return self.send(200, {"ok": True})
        if len(parts) == 3 and parts[:2] == ["api", "change"]:
            self.store.delete_change(parts[2])
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})


def make_server(store: Store, port: int = PORT, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"store": store})
    return ThreadingHTTPServer((host, port), handler)
