"""Plain text → a proposal: what would change. Nothing is saved here; the user confirms first.

Rules only (no model yet). Understands, in English with some Czech:
  add      "dance classes on Sundays 18:00–19:30 from 4 January to 28 June 2027"
           "competition on 18 Dec 8:00-15:00"
  move     "next week, instead of friday, we have orchestra on thursday"
           "orchestra moved from friday to thursday at 15:00"
  cancel   "no orchestra this friday", "dance is cancelled next week"
Typos are fixed by fuzzy matching ("thrusday" → thursday), and the event is picked by its title
plus the weekday ("instead of friday" → the orchestra that is on Fridays). If it is still
ambiguous, the proposal offers choices.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher, get_close_matches

from .model import DAY_NAMES, DAYS, Series, Store, monday, new_id

DAY_WORDS = {
    "monday": "MO", "mon": "MO", "tuesday": "TU", "tue": "TU", "tues": "TU",
    "wednesday": "WE", "wed": "WE", "thursday": "TH", "thu": "TH", "thur": "TH", "thurs": "TH",
    "friday": "FR", "fri": "FR", "saturday": "SA", "sat": "SA", "sunday": "SU", "sun": "SU",
    "pondělí": "MO", "pondeli": "MO", "úterý": "TU", "utery": "TU", "středa": "WE", "středu": "WE",
    "streda": "WE", "stredu": "WE", "čtvrtek": "TH", "ctvrtek": "TH", "pátek": "FR", "patek": "FR",
    "sobota": "SA", "sobotu": "SA", "neděle": "SU", "neděli": "SU", "nedele": "SU", "nedeli": "SU",
}
FULL_DAY_WORDS = [w for w in DAY_WORDS if len(w) >= 5]
_MONTHS_EN = ["january", "february", "march", "april", "may", "june", "july", "august",
              "september", "october", "november", "december"]
_MONTHS_CZ = [("leden", "ledna"), ("únor", "února"), ("březen", "března"), ("duben", "dubna"),
              ("květen", "května"), ("červen", "června"), ("červenec", "července"), ("srpen", "srpna"),
              ("září",), ("říjen", "října"), ("listopad", "listopadu"), ("prosinec", "prosince")]
MONTHS = {}
for _n, _m in enumerate(_MONTHS_EN, 1):
    MONTHS[_m] = _n
    MONTHS[_m[:3]] = _n
MONTHS["sept"] = 9
for _n, _forms in enumerate(_MONTHS_CZ, 1):
    for _f in _forms:
        MONTHS[_f] = _n

# keyword → meaning
KEYWORDS = {
    "instead": "instead", "místo": "instead", "misto": "instead", "rather": "instead",
    "moved": "move", "move": "move", "moving": "move", "přesunuto": "move", "přesun": "move",
    "cancelled": "cancel", "canceled": "cancel", "cancel": "cancel", "off": "cancel",
    "zrušeno": "cancel", "zrušená": "cancel", "zrušený": "cancel", "zruseno": "cancel", "odpadá": "cancel",
    "every": "every", "each": "every", "weekly": "every", "každý": "every", "každou": "every",
    "každé": "every", "kazdy": "every",
    "until": "until", "till": "until", "untill": "until", "through": "until",
    "from": "from", "od": "from", "starting": "from", "since": "from",
    "next": "next", "příští": "next", "pristi": "next", "následující": "next",
    "this": "this", "tento": "this", "tenhle": "this", "tuto": "this", "tenhle": "this",
    "week": "week", "týden": "week", "tyden": "week", "týdnu": "week",
    "today": "today", "dnes": "today", "tomorrow": "tomorrow", "zítra": "tomorrow", "zitra": "tomorrow",
    "weekdays": "weekdays", "weekend": "weekend", "weekends": "weekend", "daily": "daily",
    "end": "end", "konce": "end",
}
NO_WORDS = {"no", "není", "neni", "nebude"}
SMALL = {"of", "on", "at", "in", "to", "the", "a", "an", "and", "a", "v", "ve", "na", "do", "we", "i",
         "have", "has", "is", "are", "it", "there", "will", "be", "our", "my", "with", "for", "s", "se",
         "but", "so", "then", "its", "it's", "-", "new", "thing", "add", "about"}
FIX_VOCAB = sorted({w for w in list(DAY_WORDS) + list(MONTHS) + list(KEYWORDS) if len(w) >= 5})

TOKEN = re.compile(
    r"(?P<iso>\d{4}-\d{2}-\d{2})"
    r"|(?P<dm>\d{1,2}\.\s?\d{1,2}\.(?:\s?\d{4})?)"
    r"|(?P<time>\d{1,2}[:.]\d{2}(?:\s*[ap]\.?m\.?)?|\d{1,2}\s*[ap]\.?m\.?)"
    r"|(?P<num>\d+)(?:st|nd|rd|th)?"
    r"|(?P<word>[^\W\d_]+(?:'[^\W\d_]+)?)"
    r"|(?P<punct>[,;:\-–—/])",
    re.I,
)
PREFIX = re.compile(r"^\s*(new( thing| event)?|add|nové?|přidej)\s*[:\-]\s*", re.I)


@dataclass
class Tok:
    raw: str
    kind: str  # day date time num word small kw no month punct
    val: object = None
    bind: str | None = None  # "this"/"next" for a day ("this friday")
    role: str | None = None  # "from"/"to" for a day/date
    plural: bool = False
    used: bool = False


@dataclass
class Ctx:
    today: dt.date
    fixes: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


# ------------------------------------------------------------------ helpers
def fmt(day: dt.date) -> str:
    return f"{DAY_NAMES[day.weekday()][:3]} {day.day} {calendar.month_abbr[day.month]} {day.year}"


def hhmm(raw: str) -> str:
    m = re.match(r"(\d{1,2})(?:[:.](\d{2}))?\s*([ap])?", raw.lower())
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap == "p" and h < 12:
        h += 12
    if ap == "a" and h == 12:
        h = 0
    return f"{h:02d}:{mi:02d}"


def add_minutes(t: str, minutes: int) -> str:
    h, m = map(int, t.split(":"))
    total = min(h * 60 + m + minutes, 23 * 60 + 59)
    return f"{total // 60:02d}:{total % 60:02d}"


def minutes(t: str) -> int:
    h, m = map(int, t.split(":"))
    return h * 60 + m


def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def infer_date(day: int, month: int, year: int | None, ref: dt.date) -> dt.date:
    if year:
        return dt.date(year, month, day)
    cand = dt.date(ref.year, month, min(day, calendar.monthrange(ref.year, month)[1]))
    if cand < ref:
        cand = dt.date(ref.year + 1, month, min(day, calendar.monthrange(ref.year + 1, month)[1]))
    return cand


# ------------------------------------------------------------------ tokens
def tokenize(text: str, ctx: Ctx, known_titles: set[str]) -> list[Tok]:
    toks: list[Tok] = []
    for m in TOKEN.finditer(text):
        kind = m.lastgroup
        raw = m.group(0)
        low = raw.lower()
        if kind == "iso":
            toks.append(Tok(raw, "date", {"date": dt.date.fromisoformat(raw)}))
        elif kind == "dm":
            parts = [p for p in re.split(r"[.\s]+", raw) if p]
            if 1 <= int(parts[1]) <= 12 and 1 <= int(parts[0]) <= 31:
                toks.append(Tok(raw, "date", {"d": int(parts[0]), "m": int(parts[1]),
                                              "y": int(parts[2]) if len(parts) > 2 else None}))
            else:  # "18.00." at the end of a sentence is a time
                toks.append(Tok(raw, "time", hhmm(raw)))
        elif kind == "time":
            toks.append(Tok(raw, "time", hhmm(raw)))
        elif kind == "num":
            toks.append(Tok(raw, "num", int(m.group("num"))))
        elif kind == "punct":
            toks.append(Tok(raw, "punct", "-" if raw in "-–—" else raw))
        else:
            toks.append(word_token(raw, low, ctx, known_titles))
    return toks


def word_token(raw: str, low: str, ctx: Ctx, known_titles: set[str]) -> Tok:
    def classify(w: str) -> Tok | None:
        if w in DAY_WORDS:
            return Tok(raw, "day", DAY_WORDS[w])
        if w.endswith("s") and w[:-1] in DAY_WORDS and len(w) > 4:
            return Tok(raw, "day", DAY_WORDS[w[:-1]], plural=True)
        if w in MONTHS:
            return Tok(raw, "month", MONTHS[w])
        if w in KEYWORDS:
            return Tok(raw, "kw", KEYWORDS[w])
        if w in NO_WORDS:
            return Tok(raw, "no", w)
        return None

    tok = classify(low)
    if tok:
        return tok
    if low in SMALL:
        return Tok(raw, "small", low)
    if len(low) >= 4 and low not in known_titles:
        plural = low.endswith("s") and len(low) > 5
        cutoff = 0.8 if len(low) >= 5 else 0.85  # "evry" → every, but "text" stays text
        for cand in ([low[:-1]] if plural else []) + [low]:
            hit = get_close_matches(cand, FIX_VOCAB, n=1, cutoff=cutoff)
            if hit:
                tok = classify(hit[0] + ("s" if plural and cand == low[:-1] else ""))
                if tok:
                    ctx.fixes.append([raw, hit[0] + ("s" if plural and cand == low[:-1] else "")])
                    return tok
    return Tok(raw, "word", raw)


def combine(toks: list[Tok]) -> list[Tok]:
    """Numbers + months → dates; 'end of May' → last day; bind this/next; mark from/to roles."""
    out: list[Tok] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        nxt2 = toks[i + 2] if i + 2 < len(toks) else None

        def year_at(k):
            return toks[k].val if k < len(toks) and toks[k].kind == "num" and toks[k].val > 1900 else None

        if t.kind == "num" and 1 <= t.val <= 31 and nxt and nxt.kind == "month":
            y = year_at(i + 2)
            out.append(Tok(f"{t.raw} {nxt.raw}", "date", {"d": t.val, "m": nxt.val, "y": y}))
            i += 3 if y else 2
            continue
        if t.kind == "month" and nxt and nxt.kind == "num" and 1 <= nxt.val <= 31:
            y = year_at(i + 2)
            out.append(Tok(f"{t.raw} {nxt.raw}", "date", {"d": nxt.val, "m": t.val, "y": y}))
            i += 3 if y else 2
            continue
        if t.kind == "kw" and t.val == "end" and nxt and nxt.raw.lower() == "of" and nxt2 and nxt2.kind == "month":
            y = year_at(i + 3)
            out.append(Tok(f"end of {nxt2.raw}", "date", {"end_of": nxt2.val, "y": y}))
            i += 4 if y else 3
            continue
        if t.kind == "kw" and t.val == "end" and nxt and nxt.kind == "month":  # "do konce května"
            out.append(Tok(f"end of {nxt.raw}", "date", {"end_of": nxt.val, "y": year_at(i + 2)}))
            i += 3 if year_at(i + 2) else 2
            continue
        out.append(t)
        i += 1

    for i, t in enumerate(out):
        if t.kind not in ("day", "date"):
            continue
        prev = [p for p in out[max(0, i - 4):i] if p.kind != "punct"][-3:]
        if t.kind == "day" and prev and prev[-1].kind == "kw" and prev[-1].val in ("this", "next"):
            t.bind = prev[-1].val
        for p in reversed(prev):
            if p.kind == "kw" and p.val in ("instead", "from"):
                t.role = "from"
                break
            if p.raw.lower() in ("than",):
                t.role = "from"
                break
            if (p.kind == "kw" and p.val == "until") or p.raw.lower() in ("to", "do", "till") or p.val == "-":
                t.role = "to"
                break
            if p.kind in ("day", "date", "time", "word"):
                break
    return out


# ------------------------------------------------------------------ resolution
def week_anchor(toks: list[Tok], today: dt.date) -> dt.date | None:
    for a, b in zip(toks, toks[1:]):
        if a.kind == "kw" and b.kind == "kw" and b.val == "week":
            if a.val == "next":
                return monday(today) + dt.timedelta(days=7)
            if a.val == "this":
                return monday(today)
    return None


def resolve(t: Tok, today: dt.date, anchor: dt.date | None, ref: dt.date | None = None) -> dt.date:
    if t.kind == "date":
        v = t.val
        if "date" in v:
            return v["date"]
        if "end_of" in v:
            base = ref or today
            year = v["y"] or (base.year if v["end_of"] >= base.month else base.year + 1)
            return dt.date(year, v["end_of"], calendar.monthrange(year, v["end_of"])[1])
        return infer_date(v["d"], v["m"], v["y"], ref or today)
    idx = DAYS.index(t.val)
    if t.bind == "this":
        return monday(today) + dt.timedelta(days=idx)
    if t.bind == "next":
        delta = (idx - today.weekday()) % 7 or 7
        return today + dt.timedelta(days=delta)
    if anchor:
        return anchor + dt.timedelta(days=idx)
    return today + dt.timedelta(days=(idx - today.weekday()) % 7)


def content_words(toks: list[Tok]) -> list[str]:
    return [t.raw for t in toks if t.kind == "word"]


def match_series(store: Store, words: list[str]) -> list[tuple[Series, float]]:
    """Series whose title fits the words, best first. No words → every series (score 0)."""
    if not words:
        return [(s, 0.0) for s in store.series.values()]
    out = []
    for s in store.series.values():
        title_words = [w for w in re.findall(r"[^\W\d_]+", s.title.lower()) if len(w) >= 3]
        score = 0.0
        for tw in title_words:
            best = max((similar(tw, w) for w in words), default=0)
            if best >= 0.8:
                score += best
        if score:
            out.append((s, score))
    out.sort(key=lambda x: -x[1])
    # "chamber orchestra" fits Chamber orchestra (2 words) better than Youth orchestra (1 word)
    return [x for x in out if x[1] >= out[0][1] - 0.5] if out else out


def label(s: Series, store: Store) -> str:
    """Title, plus its weekdays when another series has a similar title (two orchestras)."""
    mine = {w for w in re.findall(r"[^\W\d_]+", s.title.lower()) if len(w) >= 4}
    twins = [o for o in store.series.values() if o.id != s.id
             and mine & {w for w in re.findall(r"[^\W\d_]+", o.title.lower()) if len(w) >= 4}]
    if twins and s.days:
        return f"{s.title} ({', '.join(DAY_NAMES[DAYS.index(x)][:3] for x in s.days)})"
    return s.title


def clashes(store: Store, day: dt.date, start: str, end: str, skip_series: str | None = None) -> list[str]:
    out = []
    for o in store.occurrences(day, day, include_cancelled=False):
        if o["series"] == skip_series:
            continue
        if minutes(o["start"]) < minutes(end) and minutes(start) < minutes(o["end"]):
            out.append(f"Clashes with {o['title']} {o['start']}–{o['end']} on {fmt(day)}")
    return out


# ------------------------------------------------------------------ main entry
def parse(text: str, store: Store, today: dt.date | None = None) -> dict:
    ctx = Ctx(today or dt.date.today())
    text = PREFIX.sub("", text.strip())
    if not text:
        return {"ok": False, "error": "Type what's happening, e.g. “dance on Sundays 18:00–19:30”."}
    known = {w.lower() for s in store.series.values() for w in re.findall(r"[^\W\d_]+", s.title)}
    toks = combine(tokenize(text, ctx, known))
    kinds = {t.val for t in toks if t.kind == "kw"}
    if "cancel" in kinds or any(t.kind == "no" for t in toks):
        res = parse_cancel(toks, store, ctx)
    elif "instead" in kinds or "move" in kinds:
        res = parse_move(toks, store, ctx)
    else:
        res = parse_add(toks, store, ctx)
    res.setdefault("ok", "error" not in res)
    res["fixes"] = ctx.fixes
    res["warnings"] = ctx.warnings + res.get("warnings", [])
    res["text"] = text
    return res


def times_of(toks: list[Tok]) -> list[str]:
    return [t.val for t in toks if t.kind == "time"]


def parse_add(toks: list[Tok], store: Store, ctx: Ctx) -> dict:
    today = ctx.today
    kinds = {t.val for t in toks if t.kind == "kw"}
    days = [t for t in toks if t.kind == "day"]
    dates = [t for t in toks if t.kind == "date"]
    codes = [t.val for t in days]
    if "weekdays" in kinds:
        codes += DAYS[:5]
    if "weekend" in kinds:
        codes += DAYS[5:]
    if "daily" in kinds or any(a.kind == "kw" and a.val == "every" and b.raw.lower() == "day"
                               for a, b in zip(toks, toks[1:])):
        codes = list(DAYS)
    codes = [c for c in DAYS if c in codes]
    repeating = bool(codes) and (
        "every" in kinds or "weekdays" in kinds or "weekend" in kinds or "daily" in kinds
        or any(t.plural for t in days) or any(t.role for t in dates) or len(codes) > 1)

    times = times_of(toks)
    if not times:
        return {"error": "I couldn't find a time. Add one like 18:00–19:30."}
    start = times[0]
    if len(times) > 1:
        end = times[1]
    else:
        end = add_minutes(start, 60)
        ctx.warnings.append("No end time given, so I made it 1 hour long.")
    if minutes(end) <= minutes(start):
        return {"error": f"It ends ({end}) before it starts ({start})."}

    location = take_location(toks)
    title = take_title(toks)
    if not title:
        return {"error": "I couldn't tell what the event is called."}

    if repeating:
        from_tok = next((t for t in dates if t.role == "from"), None)
        until_tok = next((t for t in dates if t.role == "to"), None)
        loose = [t for t in dates if not t.role]
        if not from_tok and loose and len(dates) >= 2:
            from_tok = loose.pop(0)
        if not until_tok and loose:
            until_tok = loose.pop(0)
        first = resolve(from_tok, today, None) if from_tok else today
        until = resolve(until_tok, today, None, ref=first) if until_tok else None
        if until and until < first:
            return {"error": f"It ends ({fmt(until)}) before it starts ({fmt(first)})."}
        wanted = {DAYS.index(c) for c in codes}
        snapped = first
        while snapped.weekday() not in wanted:
            snapped += dt.timedelta(days=1)
        if from_tok and snapped != first:
            ctx.warnings.append(f"{fmt(first)} isn't a {'/'.join(DAY_NAMES[DAYS.index(c)] for c in codes)}, "
                                f"so the first one is {fmt(snapped)}.")
        s = Series(title=title, first=snapped.isoformat(), start=start, end=end, days=codes,
                   until=until.isoformat() if until else None, location=location)
    else:
        if dates:
            day = resolve(dates[0], today, None)
        elif days:
            day = resolve(days[0], today, week_anchor(toks, today))
        elif "tomorrow" in kinds:
            day = today + dt.timedelta(days=1)
        elif "today" in kinds:
            day = today
        else:
            return {"error": "When is it? Give a day (“on Sundays”, “next Friday”) or a date (“18 Dec”)."}
        s = Series(title=title, first=day.isoformat(), start=start, end=end, location=location)

    upcoming = list(s.dates(max(today, dt.date.fromisoformat(s.first)), dt.date(9999, 1, 1)
                            if s.until or s.one_off else today + dt.timedelta(days=400)))
    warnings = []
    for o in store.series.values():
        if similar(o.title, s.title) >= 0.8 and (set(o.days) & set(s.days) or o.first == s.first):
            warnings.append(f"You already have {label(o, store)}. This adds another one.")
    for day in upcoming[:8]:
        warnings += clashes(store, day, start, end)

    when = (f"every {', '.join(DAY_NAMES[DAYS.index(c)] for c in codes)}" if not s.one_off
            else f"on {fmt(dt.date.fromisoformat(s.first))}")
    span = ""
    if not s.one_off:
        span = f", from {fmt(dt.date.fromisoformat(s.first))}"
        span += f" until {fmt(dt.date.fromisoformat(s.until))} ({len(upcoming)}×)" if s.until else ", no end date"
    summary = f"Add “{s.title}” {when}, {start}–{end}{span}" + (f", at {location}" if location else "")
    return {"kind": "add", "summary": summary, "warnings": warnings,
            "preview": [fmt(x) for x in upcoming[:5]],
            "actions": [{"op": "add_series", "series": s.__dict__.copy()}]}


def take_location(toks: list[Tok]) -> str:
    for i, t in enumerate(toks):
        if i == 0 or t.kind != "small" or t.val not in ("in", "at", "v", "ve", "na"):
            continue
        run = []
        for u in toks[i + 1:]:
            if u.kind in ("word", "small") and not u.used:
                run.append(u)
            else:
                break
        while run and run[-1].kind == "small":
            run.pop()
        if any(u.kind == "word" for u in run):
            t.used = True
            for u in run:
                u.used = True
            words = [u.raw for u in run]
            if words and words[0].lower() == "the":
                words = words[1:]
            return " ".join(words)
    return ""


def take_title(toks: list[Tok]) -> str:
    runs, cur = [], []
    for t in toks:
        if t.kind in ("word", "small") and not t.used:
            cur.append(t)
        else:
            if cur:
                runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    for run in runs:
        while run and run[0].kind == "small":
            run = run[1:]
        while run and run[-1].kind == "small":
            run = run[:-1]
        if any(t.kind == "word" for t in run):
            title = " ".join(t.raw for t in run)
            return title[0].upper() + title[1:]
    return ""


def occurrence_options(store: Store, cands: list[Series], frm: dt.date, to: dt.date) -> list[tuple[Series, dt.date]]:
    out = []
    for s in cands:
        for day in s.dates(frm, to):
            c = store.change_for(s.id, day)
            if not (c and c.kind == "cancel"):
                out.append((s, day))
    out.sort(key=lambda x: x[1])
    return out


def next_on_weekday(store: Store, cands: list[Series], day: dt.date) -> list[tuple[Series, dt.date]]:
    """The first date from `day` on (same weekday, up to 9 weeks) that has a matching occurrence."""
    later = [f for f in occurrence_options(store, cands, day, day + dt.timedelta(days=63))
             if f[1].weekday() == day.weekday()]
    return [f for f in later if f[1] == later[0][1]] if later else []


def pick(options: list[dict], what: str) -> dict:
    if not options:
        return {"error": what}
    if len(options) == 1:
        return options[0]
    return {"kind": options[0]["kind"], "summary": "Which one did you mean?",
            "choices": [{"label": o["summary"], "actions": o["actions"], "warnings": o.get("warnings", [])}
                        for o in options]}


def parse_move(toks: list[Tok], store: Store, ctx: Ctx) -> dict:
    today = ctx.today
    anchor = week_anchor(toks, today)
    points = [t for t in toks if t.kind in ("day", "date")]
    src = next((t for t in points if t.role == "from"), None)
    dst = next((t for t in points if t is not src and t.role != "from"), None)
    if not src and len(points) >= 2 and any(t.kind == "kw" and t.val == "move" for t in toks):
        src, dst = points[0], points[1]
    times = times_of(toks)
    words = content_words(toks)
    cands = [s for s, _ in match_series(store, words)]
    if not cands:
        return {"error": f"I don't know any event called “{' '.join(words)}”." if words
                else "There's nothing in the schedule yet."}

    if src:
        src_day = resolve(src, today, anchor)
        found = occurrence_options(store, cands, src_day, src_day)
        if not found and not anchor and src.kind == "day" and not src.bind:
            found = next_on_weekday(store, cands, src_day)  # "instead of friday": the next friday that has it
        if not found:
            return {"error": f"Nothing matching is on {fmt(src_day)}."}
    else:
        # only the new day given: find the occurrence in that week
        if not dst:
            return {"error": "Moved to when? Say the day, e.g. “… on Thursday instead of Friday”."}
        probe = resolve(dst, today, anchor)
        week = monday(probe)
        found = occurrence_options(store, cands, week, week + dt.timedelta(days=6))
        if not found:
            return {"error": f"Nothing matching is in the week of {fmt(week)}."}

    options = []
    for s, day in found:
        if dst:
            new_day = (resolve(dst, today, None) if dst.kind == "date" or dst.bind
                       else monday(day) + dt.timedelta(days=DAYS.index(dst.val)))
        elif times:
            new_day = day  # same day, new time
        else:
            return {"error": "Moved to when? Give a day or a time."}
        start, end = s.start, s.end
        if times:
            start = times[0]
            end = times[1] if len(times) > 1 else add_minutes(start, minutes(s.end) - minutes(s.start))
        if new_day == day and (start, end) == (s.start, s.end):
            continue
        change = {"id": new_id(), "series": s.id, "date": day.isoformat(), "kind": "move",
                  "new_date": new_day.isoformat(), "new_start": start, "new_end": end}
        what = (f"Move “{label(s, store)}” from {fmt(day)} to {fmt(new_day)}, {start}–{end}"
                if new_day != day else f"Move “{label(s, store)}” on {fmt(day)} to {start}–{end}")
        options.append({"kind": "move", "summary": what, "actions": [{"op": "add_change", "change": change}],
                        "warnings": clashes(store, new_day, start, end, skip_series=s.id)})
    return pick(options, "That's already when it is.")


def parse_cancel(toks: list[Tok], store: Store, ctx: Ctx) -> dict:
    today = ctx.today
    anchor = week_anchor(toks, today)
    points = [t for t in toks if t.kind in ("day", "date")]
    words = content_words(toks)
    cands = [s for s, _ in match_series(store, words)]
    if not cands:
        return {"error": f"I don't know any event called “{' '.join(words)}”." if words
                else "There's nothing in the schedule yet."}
    found: list[tuple[Series, dt.date]] = []
    ambiguous = False
    if points:
        for p in points:
            day = resolve(p, today, anchor)
            hits = occurrence_options(store, cands, day, day)
            if not hits and p.kind == "day" and not p.bind and not anchor:
                hits = next_on_weekday(store, cands, day)
            if not hits:
                return {"error": f"Nothing matching is on {fmt(day)}."}
            ambiguous |= len(hits) > 1
            found += hits
    elif anchor:
        found = occurrence_options(store, cands, anchor, anchor + dt.timedelta(days=6))
    elif "today" in {t.val for t in toks if t.kind == "kw"}:
        found = occurrence_options(store, cands, today, today)
    elif "tomorrow" in {t.val for t in toks if t.kind == "kw"}:
        found = occurrence_options(store, cands, today + dt.timedelta(days=1), today + dt.timedelta(days=1))
    else:
        nxt = occurrence_options(store, cands, today, today + dt.timedelta(days=60))
        found = nxt[:1] if len({s.id for s, _ in nxt[:3]}) == 1 else nxt[:len(cands)]
    if not found:
        return {"error": "There's nothing matching to cancel then."}

    def option(items):
        acts = [{"op": "add_change", "change": {"id": new_id(), "series": s.id, "date": day.isoformat(),
                                                "kind": "cancel"}} for s, day in items]
        def on(s, day):
            c = store.change_for(s.id, day)
            if c and c.kind == "move" and c.new_date:
                return f"on {fmt(dt.date.fromisoformat(c.new_date))} (moved from {fmt(day)})"
            return f"on {fmt(day)}"
        what = "; ".join(f"“{label(s, store)}” {on(s, day)}" for s, day in items)
        return {"kind": "cancel", "summary": f"Cancel {what}", "actions": acts}

    if len(found) == 1 or (points and not ambiguous):
        return option(found)
    options = [option([f]) for f in found] + [option(found)]
    options[-1]["summary"] = "All of them: " + options[-1]["summary"][len("Cancel "):]
    return pick(options, "")
