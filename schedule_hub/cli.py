"""sched serve [--port N] [--open] | sched week [--next] [--json] | sched add "text" [--yes] [--json]"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

from .model import Store, monday
from .parse import parse
from .server import PORT, data_path, make_server, today, week


def print_week(data: dict) -> None:
    for day in data["days"]:
        date = dt.date.fromisoformat(day["date"])
        print(f"{day['name'][:3]} {date.day:2d}.{date.month}." + ("  ← today" if day["today"] else ""))
        for o in day["items"]:
            mark = {"cancelled": "  (cancelled)", "moved": f"  (moved from {o['regular_date']})"}.get(o["status"], "")
            where = f", {o['location']}" if o["location"] else ""
            print(f"   {o['start']}–{o['end']}  {o['title']}{where}{mark}")


def ask_and_apply(store: Store, res: dict, yes: bool) -> int:
    for f in res.get("fixes", []):
        print(f"  (read “{f[0]}” as “{f[1]}”)")
    if not res["ok"]:
        print(res["error"])
        return 1
    choices = res.get("choices")
    if choices:
        print(res["summary"])
        for i, c in enumerate(choices, 1):
            print(f"  {i}. {c['label']}")
        if yes:
            print("Ambiguous; not saved (pick one without --yes).")
            return 1
        pick = input("Number (empty = cancel): ").strip()
        if not pick.isdigit() or not 1 <= int(pick) <= len(choices):
            print("Not saved.")
            return 1
        chosen = choices[int(pick) - 1]
        actions, warnings = chosen["actions"], chosen.get("warnings", [])
    else:
        print(res["summary"])
        for p in res.get("preview", []):
            print(f"   · {p}")
        actions, warnings = res["actions"], []
    for w in res.get("warnings", []) + warnings:
        print(f"  ! {w}")
    if not yes and input("Save? [y/N] ").strip().lower() not in ("y", "yes", "a", "ano"):
        print("Not saved.")
        return 1
    store.apply(actions)
    print("Saved.")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="sched", description="My whole schedule in one place.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the web page on localhost")
    s.add_argument("--port", type=int, default=PORT)
    s.add_argument("--open", action="store_true", help="open it in the browser")
    w = sub.add_parser("week", help="this week (or --next)")
    w.add_argument("--next", action="store_true")
    w.add_argument("--json", action="store_true")
    a = sub.add_parser("add", help="add / move / cancel in plain language")
    a.add_argument("text", nargs="+")
    a.add_argument("--yes", action="store_true", help="save without asking (only if unambiguous)")
    a.add_argument("--json", action="store_true", help="print the proposal, save nothing")
    args = p.parse_args(argv)
    store = Store(data_path())

    if args.cmd == "serve":
        url = f"http://127.0.0.1:{args.port}"
        print(f"schedule on {url}  (data: {store.path})", flush=True)
        if args.open:
            import webbrowser
            webbrowser.open(url)
        try:
            make_server(store, args.port).serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if args.cmd == "week":
        start = monday(today()) + dt.timedelta(days=7 if args.next else 0)
        data = week(store, start)
        if args.json:
            json.dump(data, sys.stdout, ensure_ascii=False, indent=1)
            print()
        else:
            print_week(data)
        return 0
    res = parse(" ".join(args.text), store, today())
    if args.json:
        json.dump(res, sys.stdout, ensure_ascii=False, indent=1)
        print()
        return 0 if res["ok"] else 1
    return ask_and_apply(store, res, args.yes)
