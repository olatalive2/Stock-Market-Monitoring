#!/usr/bin/env python3
"""What's coming: company earnings (Nasdaq calendar, free), Fed meetings (federalreserve.gov), US jobs report (estimated: first Friday).
CPI/inflation dates are NOT available from a free automatic source (BLS blocks bots), so they are not listed."""
import re, html, datetime as dt
import agent, scan

MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], 1)}
WHEN = {"time-pre-market": "πριν το άνοιγμα", "time-after-hours": "μετά το κλείσιμο", "time-not-supplied": "ώρα άγνωστη"}

def fomc_dates():
    """Decision days (last day of each meeting) from the Fed calendar page."""
    r = agent.get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", headers=agent.UA)
    if not r: return []
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", r.text)))
    out = []
    for m in re.finditer(r"(20\d\d) FOMC Meetings", t):
        y = int(m.group(1)); seg = t[m.end(): m.end() + 3500]
        nxt = re.search(r"20\d\d FOMC Meetings|Note:", seg); seg = seg[: nxt.start()] if nxt else seg
        for mm in re.finditer(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:\s*-\s*(\d{1,2}))?(\*)?", seg):
            mon, d1, d2 = MONTHS[mm.group(1)], int(mm.group(2)), mm.group(3)
            try: out.append(dt.date(y, mon, int(d2) if d2 else d1))
            except ValueError: pass
    return sorted(set(out))

# Official BLS release dates (8:30 ET), taken from bls.gov/schedule (BLS can still change them; last modified 2026-10-09).
BLS = {
    "CPI (πληθωρισμός)": ["2026-12-10", "2027-01-13", "2027-02-11", "2027-03-10", "2027-11-10", "2027-12-10"],
    "Έκθεση απασχόλησης": ["2026-12-04", "2027-01-08", "2027-02-05", "2027-03-05", "2027-04-02"],
}

def bls_dates(start, end):
    out = []
    for name, ds in BLS.items():
        for d in ds:
            d = dt.date.fromisoformat(d)
            if start <= d <= end: out.append((d, name))
    return out

def jobs_report_dates(start, end):
    """First Friday of each month (ESTIMATE: BLS occasionally shifts it)."""
    out = []; d = dt.date(start.year, start.month, 1)
    while d <= end:
        fri = d + dt.timedelta(days=(4 - d.weekday()) % 7)
        if start <= fri <= end: out.append(fri)
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out

_DAY = {}
def earnings_day(d):
    """All Nasdaq-calendar rows for one date (cached in-process)."""
    if d not in _DAY:
        r = agent.get(f"https://api.nasdaq.com/api/calendar/earnings?date={d.isoformat()}", headers=agent.UA)
        try: _DAY[d] = (r.json().get("data") or {}).get("rows") or []
        except Exception: _DAY[d] = []
    return _DAY[d]

def next_earnings(sym, today=None, horizon=7):
    """(date, when) if `sym` reports within `horizon` days, else None."""
    today = today or dt.date.today()
    for i in range(horizon + 1):
        d = today + dt.timedelta(days=i)
        if d.weekday() >= 5: continue
        for row in earnings_day(d):
            if row["symbol"] == sym: return d, WHEN.get(row.get("time"), "")
    return None

def earnings(symbols, start, end):
    """[(date, symbol, when, eps_forecast, fiscal_quarter)] for symbols reporting in [start, end]. Skips failed days silently."""
    sy = set(symbols); out = []; d = start
    while d <= end:
        if d.weekday() < 5:
            r = agent.get(f"https://api.nasdaq.com/api/calendar/earnings?date={d.isoformat()}", headers=agent.UA)
            try:
                for row in (r.json().get("data") or {}).get("rows") or []:
                    if row["symbol"] in sy:
                        out.append((d, row["symbol"], WHEN.get(row.get("time"), ""), row.get("epsForecast", ""), row.get("fiscalQuarterEnding", "")))
            except Exception: pass
        d += dt.timedelta(days=1)
    return out

def compact(days=7, today=None):
    """[(date, text)] grouped by day: macro events + earnings tickers per day (short, for tables)."""
    today = today or dt.date.today(); end = today + dt.timedelta(days=days)
    syms = [s for s in scan.watchlist(["US"]) if s not in ("SPY", "QQQ")] + [s for s, v in __import__("universe").load().items() if v["tier"] in ("large", "mid")]
    rows = [(d, "FED απόφαση επιτοκίων") for d in fomc_dates() if today <= d <= end]
    rows += [(d, n.replace(" (πληθωρισμός)", "").replace("Έκθεση ", "")) for d, n in bls_dates(today, end)]
    by = {}
    for d, s, when, eps, q in earnings(syms, today, end): by.setdefault(d, []).append(s)
    for d, ss in by.items(): rows.append((d, "Αποτελέσματα: " + " ".join(sorted(ss)[:9]) + (f" +{len(ss) - 9}" if len(ss) > 9 else "")))
    return sorted(rows)

def build(days=10, today=None):
    today = today or dt.date.today(); end = today + dt.timedelta(days=days)
    syms = [s for s in scan.watchlist(["US"]) if s not in ("SPY", "QQQ")] + [s for s, v in __import__("universe").load().items() if v["tier"] == "large"]
    L = []
    ev = [(d, "🏦 Συνεδρίαση Fed (απόφαση επιτοκίων)") for d in fomc_dates() if today <= d <= end]
    ev += [(d, f"🇺🇸 {n} (BLS, 8:30 ET)") for d, n in bls_dates(today, end)]
    known = {d for d, _ in bls_dates(today, end) if "απασχόλησης" in _}
    ev += [(d, "👷 Έκθεση απασχόλησης ΗΠΑ (εκτίμηση: 1η Παρασκευή)") for d in jobs_report_dates(today, end) if d not in known and d.year < 2027]
    try: import history
    except Exception: history = None
    for d, s, when, eps, q in earnings(syms, today, end):
        hist_note = (history.reaction_summary(s) if history else "")
        ev.append((d, f"📊 Αποτελέσματα {s} ({when}" + (f", αναμενόμενα EPS {eps}" if eps else "") + ")" + (f" — {hist_note}" if hist_note else "")))
    for d, txt in sorted(ev): L.append(f"   {d.strftime('%a %d/%m')}  {txt}")
    return L

if __name__ == "__main__":
    print("\n".join(build()) or "Τίποτα προγραμματισμένο στο ορίζοντα.")
