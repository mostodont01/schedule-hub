# schedule-hub

One place that knows my whole schedule — school, clubs, rehearsals, competitions and one-off
events — hosted on my always-on home server, readable from my phone, my laptop and Claude.

Part of Mission control (the dashboard for all my projects and machines).

## Idea

- **Single source of truth** on the server (a calendar store, e.g. CalDAV).
- **Importers** pull in external calendars (Google Calendar, the school system, the school intranet).
- **Own timetables** entered by hand.
- **Plain-language input**: "dance on Sundays 18:00–19:30 from … to …" → a small local model
  turns it into a (recurring) event, shows what it understood, and saves only after I confirm.
- **Claude access** via a CLI and an MCP tool ("what am I doing on Thursday?").

## Status

**v0.1 prototype (2026-12-14):** a local web page to try the idea; rules-based parser, no model yet.
The plan for the real hub (server, importers, CalDAV) is in `PLAN.md`.

## Try it

```bash
uv sync
uv run sched serve --open          # http://127.0.0.1:8793
uv run sched week [--next] [--json]
uv run sched add "next week, instead of friday, we have orchestra on thursday"
```

Data: `~/.local/share/schedule-hub/schedule.json` (`SCHEDULE_DATA` to change it;
`SCHEDULE_TODAY=2027-01-04` pretends it's another day, handy for trying “next week”).

What the text box understands (English, some Czech; typos are fixed):

| Kind | Examples |
|---|---|
| Add, repeating | `dance classes on Sundays 18:00–19:30 from 4 January to 28 June 2027`, `orchestra every Tue and Thu 16:30 to 18:00 in the music room until end of May` |
| Add, once | `competition on 18 Dec 8:00-15:00`, `math test tomorrow 8:00`, `concert 9.1. 7pm-9pm` |
| Move one | `next week, instead of friday, we have orchestra on thursday`, `orchestra moved from wednesday to tuesday at 15:00` |
| Cancel one | `no orchestra this friday`, `dance is cancelled next week` |

It picks the event by its title *and* the day: with two orchestras (Wed + Fri), “instead of friday” means
the Friday one. When it still can't tell, it asks which one. Nothing is saved before you click Save.
Everything can also be done by hand: “+ Add event”, or click an event to move / cancel just that one.

## Privacy

This repo holds only code. Calendar data, logins and tokens live on the server and are never committed.
