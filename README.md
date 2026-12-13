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

Planning — see `PLAN.md` (coming). No code yet.

## Privacy

This repo holds only code. Calendar data, logins and tokens live on the server and are never committed.
