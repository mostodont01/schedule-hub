"""The schedule: series (repeating or one-off events) plus changes to single occurrences.

Kept close to iCalendar so it maps onto CalDAV later: a series is a VEVENT with a weekly RRULE,
a change is an EXDATE (cancel) or a RECURRENCE-ID override (move).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def new_id() -> str:
    return uuid.uuid4().hex[:10]


def d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def monday(day: dt.date) -> dt.date:
    return day - dt.timedelta(days=day.weekday())


@dataclass
class Series:
    title: str
    first: str  # ISO date of the first occurrence (the only one for a one-off)
    start: str  # "HH:MM"
    end: str
    days: list[str] = field(default_factory=list)  # weekday codes; empty = one-off
    until: str | None = None  # ISO date, inclusive
    location: str = ""
    id: str = field(default_factory=new_id)

    @property
    def one_off(self) -> bool:
        return not self.days

    def dates(self, frm: dt.date, to: dt.date):
        """Regular dates of this series in [frm, to], before changes."""
        first = d(self.first)
        if self.one_off:
            if frm <= first <= to:
                yield first
            return
        last = min(to, d(self.until)) if self.until else to
        day = max(frm, first)
        wanted = {DAYS.index(x) for x in self.days}
        while day <= last:
            if day.weekday() in wanted:
                yield day
            day += dt.timedelta(days=1)

    def occurs_on(self, day: dt.date) -> bool:
        return any(True for _ in self.dates(day, day))


@dataclass
class Change:
    series: str
    date: str  # ISO date of the regular occurrence this changes
    kind: str  # "cancel" | "move"
    new_date: str | None = None
    new_start: str | None = None
    new_end: str | None = None
    id: str = field(default_factory=new_id)


class Store:
    """The whole schedule in one JSON file."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.series: dict[str, Series] = {}
        self.changes: dict[str, Change] = {}
        self.lock = threading.RLock()
        self.load()

    # --- persistence -------------------------------------------------------
    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text())
        except FileNotFoundError:
            return
        self.series = {s["id"]: Series(**s) for s in raw.get("series", [])}
        self.changes = {c["id"]: Change(**c) for c in raw.get("changes", [])}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=1, ensure_ascii=False))
        os.replace(tmp, self.path)

    def to_dict(self) -> dict:
        return {"series": [asdict(s) for s in self.series.values()],
                "changes": [asdict(c) for c in self.changes.values()]}

    # --- edits -------------------------------------------------------------
    def put_series(self, data: dict) -> Series:
        with self.lock:
            s = Series(**{k: v for k, v in data.items() if k in Series.__dataclass_fields__})
            s.days = [x for x in DAYS if x in s.days]
            if s.days:  # the first occurrence is on one of its days
                first = d(s.first)
                while DAYS[first.weekday()] not in s.days:
                    first += dt.timedelta(days=1)
                s.first = first.isoformat()
            self.series[s.id] = s
            self.save()
            return s

    def delete_series(self, sid: str) -> None:
        with self.lock:
            self.series.pop(sid, None)
            self.changes = {k: c for k, c in self.changes.items() if c.series != sid}
            self.save()

    def put_change(self, data: dict) -> Change:
        with self.lock:
            c = Change(**{k: v for k, v in data.items() if k in Change.__dataclass_fields__})
            # one change per occurrence: a new one replaces the old
            self.changes = {k: o for k, o in self.changes.items()
                            if not (o.series == c.series and o.date == c.date)}
            self.changes[c.id] = c
            self.save()
            return c

    def delete_change(self, cid: str) -> None:
        with self.lock:
            self.changes.pop(cid, None)
            self.save()

    def apply(self, actions: list[dict]) -> list[str]:
        """Apply what the parser proposed (after the user confirmed it)."""
        done = []
        with self.lock:
            for a in actions:
                if a["op"] == "add_series":
                    done.append(self.put_series(a["series"]).id)
                elif a["op"] == "add_change":
                    done.append(self.put_change(a["change"]).id)
                else:
                    raise ValueError(f"unknown op {a['op']!r}")
        return done

    # --- reading -----------------------------------------------------------
    def change_for(self, sid: str, day: dt.date) -> Change | None:
        iso = day.isoformat()
        return next((c for c in self.changes.values() if c.series == sid and c.date == iso), None)

    def occurrences(self, frm: dt.date, to: dt.date, include_cancelled: bool = True) -> list[dict]:
        """Every occurrence that ends up in [frm, to], with changes applied."""
        out = []
        margin = dt.timedelta(days=31)  # a moved occurrence can come from outside the range
        for s in self.series.values():
            for day in s.dates(frm - margin, to + margin):
                c = self.change_for(s.id, day)
                occ = {"series": s.id, "title": s.title, "location": s.location, "date": day.isoformat(),
                       "start": s.start, "end": s.end, "regular_date": day.isoformat(),
                       "status": "regular", "change": None, "one_off": s.one_off}
                if c and c.kind == "cancel":
                    occ.update(status="cancelled", change=c.id)
                    if not include_cancelled:
                        continue
                elif c and c.kind == "move":
                    occ.update(status="moved", change=c.id, date=c.new_date or occ["date"],
                               start=c.new_start or s.start, end=c.new_end or s.end)
                if frm <= d(occ["date"]) <= to:
                    out.append(occ)
        out.sort(key=lambda o: (o["date"], o["start"], o["title"]))
        return out
