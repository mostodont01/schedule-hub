# schedule-hub — plan (DRAFT, 2026-12-13)

Status: research done, architecture proposed, **open questions below**. The final plan is written
after they are answered. Building starts after 2026-12-18 (RoboCars V1 competition comes first).

## 1. What the sources offer (research 2026-12-13)

| Source | Access | Finding | Plan |
|---|---|---|---|
| Google Calendar | iCal secret address or Calendar API (OAuth) | Every calendar has a "secret address in iCal format": read-only, no OAuth needed. Writing needs the API + OAuth. | Start read-only via the secret iCal URL; write-back only if needed (question 3). |
| Edookit | `gjs.edookit.net`, username + password login | No public API, no documented iCal export found on the web, no community client. The login is a normal form, so a script can sign in. | Check in the UI for a calendar export link (question 1). Otherwise a small scraper: log in → timetable / events pages → events. |
| GJS intranet | `gjsintranet.cz`, Next.js PWA, **Google sign-in only** (better-auth) | No public API; data routes are only visible after login. A script can't do Google sign-in by itself. | Best: ask its maker for a personal read-only token or an iCal feed (already the plan in plum-launcher). Fallback: reuse a browser session cookie (expires, fragile). |
| Own timetables | `~/School/timetable.txt` (even/odd weeks, single-date changes) | Already used by the plum-launcher widget. | Import into the hub as recurring events; later the widget reads the hub instead of its own copy. |

## 2. Proposed architecture

```
 Google Calendar ─┐  (iCal URL)
 Edookit ─────────┤  (iCal link or scraper)        ┌─ phone: DAVx⁵ → any calendar app, Plum widget
 GJS intranet ────┤  (token / cookie)              ├─ laptop: `sched` CLI, GNOME Calendar (CalDAV)
 timetable.txt ───┘                                ├─ Claude: `sched --json` + MCP tool
        │ importers (systemd timers, every 15–60 min)   ├─ Mission control: "today / this week" panel
        ▼                                          │
  Radicale (CalDAV) on `server`  ◄────────── hub API (small HTTP service)
   one collection per source                        ▲
   + "own" (writable)                    plain-language input: "dance on Sundays…"
                                          → rules + local model → preview → confirm → save
```

- **Single source of truth: Radicale** (Python CalDAV server). Tiny (fits the 2 GB Atom), stores
  plain `.ics` files that can be backed up and versioned with git. One collection per source
  (`google`, `edookit`, `intranet`, `timetable`) that only its importer writes, plus `own` for things
  typed in. A re-import can never destroy hand-made events.
- **Importers**: one small Python module per source, the same interface (`fetch() → list[Event]`),
  synced by UID so a re-run is idempotent. Run as systemd timers on `server`, like its other services.
  Each writes its last success time; Mission control's problem list warns when one is stale or failing.
- **Hub API + CLI** (`sched`): `sched today`, `sched week`, `sched day thursday`, `sched free fri 14-18`,
  `sched add "…"`, all with `--json`. Logic separate from the UI so everything is testable.
- **Plain-language input**: rules first (dates, times, weekdays, "every", "until", Czech + English);
  the local model only for what the rules don't catch, forced to a JSON schema
  (llama.cpp grammar). The result is shown as a preview (title, times, repeat rule in words, the
  first few dates, clashes with existing events) and saved only after confirming. Works from the CLI,
  the Mission control page and the phone.
- **Claude access**: the CLI (`sched … --json`) right away; an MCP server (`get_schedule`,
  `find_free_time`, `draft_event` → needs your confirmation) on top of the same library.
- **Mission control**: a panel reads the hub API (today + next 7 days, clashes, stale importers).
  The hub stays its own service, so the calendar keeps working if the dashboard is down.
- **Deploy**: systemd services on `server`, `tailscale serve` for HTTPS on the tailnet, secrets in
  `~/.config/schedule-hub/` on the server (never in the repo), Radicale data in the daily backup.

## 3. Local model for parsing

Hardware: `server` = Atom x5-Z8350, 4 cores, 2 GB RAM (~1.4 GB free), no AVX (llama.cpp's `sse42`
build). Desktop = i7-4770S, 32 GB, AVX2 (Quadro K4000 too old for current CUDA builds); often offline.

Decision (2026-12-13): the tablet doesn't run a model (see answers below); parsing runs on the laptop / phone.

**Benchmark on the laptop (2026-12-13)**: llama.cpp b13132, CPU, 4 threads, JSON-schema output.

| Model | Time per input | RAM | Result |
|---|---|---|---|
| Qwen2.5-0.5B Q4_K_M | ~7 s | 0.6 GB | output lost (cut off in the log) |
| Qwen2.5-1.5B Q4_K_M | ~11–12 s (53 tok/s prompt, 13 tok/s output) | 1.8 GB | dance: right, except "from 4 January" (a Monday) not moved to the first Sunday; orchestra "Tue and Thu … until end of May": **wrong** (only TU, one-off on today) |

Conclusion: a 1.5B model alone isn't reliable for recurring events. So:
- **Rules do the structure** (weekdays, "every", "from … to …", "until end of May", times): a
  deterministic parser with tests; this covers most inputs.
- The model only fills what the rules leave (title, location, odd phrasing), and its output goes through
  the same validation (e.g. start date snapped to the first matching weekday).
- Next test (after 2026-12-18): Qwen2.5-3B / a 4B model on the laptop, and Claude Haiku, on a set of
  ~20 real example sentences (Czech + English) kept as a test file.
- The preview + confirm step stays mandatory whatever parsed it.

## 4. Answers (2026-12-13)

- **Edookit:** also signed in with Google, so no password login for a scraper. Same problem as the
  intranet: an export link (if Edookit has one) or a reused browser session. Still to check: is
  there an export / iCal link in the Edookit UI?
- **Intranet:** a read-only feed has been requested from the teacher who runs it. Waiting for the answer;
  no scraping meanwhile.
- **Model:** doesn't have to be local. Preferred: a local model on the laptop or the phone; the
  tablet only stores and serves. So parsing is a pluggable backend (see below).
- **Phone:** both: a normal calendar app (DAVx⁵ → CalDAV) **and** the Plum launcher school widget
  reads the hub (the widget then shows school + everything else).
- **Google Calendar:** not answered yet; default is read-only (secret iCal URL) at first.

### Parsing backends (follows from the answers)

Rules first; only the rest goes to a model. The client that takes the input does the parsing and
sends the hub a finished event (after the preview + confirm):

1. **Laptop:** llama.cpp + a small model, run by the `sched` CLI (benchmark below).
2. **Phone:** llama.cpp in Termux (Plum Console already runs Termux) or the hub's fallback.
3. **Fallback:** Claude Haiku (`claude -p`, as Anna does) when no local model is at hand.

## 5. First steps (after 2026-12-18), to be confirmed

1. Radicale on `server` + the `own` collection + `sched today/week` CLI reading it (tests, CI).
2. Timetable importer (`timetable.txt` → recurring events, even/odd weeks).
3. Google Calendar importer (iCal URL).
4. `sched add` with rules + preview/confirm; then the local model.
5. Edookit importer; intranet importer once access is sorted.
6. Mission control panel; MCP tool; phone (DAVx⁵ / Plum widget).
