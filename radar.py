#!/usr/bin/env python3
"""Extra early-warning radars for YOUR names + the default watchlist (free sources only), run with the Events job every 30 min:
  • analysts: consensus target / buy-sell shifts (Nasdaq) + upgrade/downgrade/initiation headlines
  • FDA / clinical: approvals, PDUFA, trial results, complete-response letters for health-care names
  • macro: reminders the evening before and the morning of FOMC / CPI / jobs, and the new reading right after (FRED public CSV, best effort)
Every alert is sent once; quiet hours are respected. Informational only, not investment advice."""
import re, os, json, hashlib, datetime as dt
from urllib.parse import quote
import feedparser
import agent, userdata, alerts, upcoming, analysts, brief

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "radar_state.json")
RATING = re.compile(r"\b(upgrad|downgrad|initiat|price target|raises? target|cuts? target|lowers? target|outperform|underperform|overweight|underweight)", re.I)
FDA = re.compile(r"\b(FDA|PDUFA|approv|clearance|complete response|clinical (trial|hold)|phase [123I]+|topline|breakthrough|advisory committee|recall)", re.I)
TARGET_MOVE, SHIFT = 3.0, 2

def load():
    try: return json.load(open(STATE, encoding="utf-8"))
    except Exception: return {}
def save(st): json.dump(st, open(STATE, "w", encoding="utf-8"))

def analyst_change(prev, cur):
    """Pure. prev/cur: dict(target,buy,hold,sell). Returns a description or ''."""
    if not prev or not cur: return ""
    out = []
    mv = (cur["target"] / prev["target"] - 1) * 100 if prev["target"] else 0
    if abs(mv) >= TARGET_MOVE: out.append(f"μέση τιμή-στόχος {prev['target']:.0f}→{cur['target']:.0f} ({mv:+.1f}%)")
    net = (cur["buy"] - cur["sell"]) - (prev["buy"] - prev["sell"])
    if abs(net) >= SHIFT: out.append(f"καθαρές συστάσεις αγοράς {net:+d} (αγορά {prev['buy']}→{cur['buy']}, πώληση {prev['sell']}→{cur['sell']})")
    return "; ".join(out)

def hid(*a): return hashlib.sha1("|".join(a).encode()).hexdigest()[:10]

def gnews(q, n=6):
    feed = feedparser.parse(f"https://news.google.com/rss/search?q={quote(q)}+when:2d&hl=en-US&gl=US&ceid=US:en")
    return [(e.title, e.link) for e in feed.entries[:n]]

def is_health(sym):
    try:
        import universe; return "Health" in ((universe.load().get(sym) or {}).get("sector") or "")
    except Exception: return False

def my_symbols():
    return [s for s in dict.fromkeys(userdata.extra_symbols() + [x for x in agent.CFG["watchlist"].get("US", []) if x not in ("SPY", "QQQ")]) if not s.endswith(".AT")]

def scan_symbol(sym, st):
    """Returns [(key, html)] for one symbol; updates st."""
    out = []
    d = analysts.target(sym)
    if d:
        prev = st.setdefault("analysts", {}).get(sym)
        ch = analyst_change(prev, d)
        if ch: out.append((f"an:{sym}:{d['target']:.0f}:{d['buy']}:{d['sell']}", f"🎓 <b>{sym}</b> — αλλαγή στους αναλυτές: {brief.esc(ch)}"))
        st["analysts"][sym] = {k: d[k] for k in ("target", "buy", "hold", "sell")}
    name = agent.company_name(sym) or sym
    for t, u in gnews(f'"{name}" analyst (upgrade OR downgrade OR "price target")', 5):
        if RATING.search(t) and (name.split()[0].lower() in t.lower() or sym in t): out.append((f"rt:{sym}:{hid(t)}", f"🎓 <b>{sym}</b> — {brief.link(u, t[:140])}"))
    if is_health(sym) or sym in userdata.extra_symbols():
        for t, u in gnews(f'"{name}" (FDA OR PDUFA OR "clinical trial")', 5):
            if FDA.search(t) and (name.split()[0].lower() in t.lower() or sym in t): out.append((f"fda:{sym}:{hid(t)}", f"💊 <b>{sym}</b> — {brief.link(u, t[:140])}"))
    return out

# ---- macro ----
MACRO_NOTE = {"FOMC": "απόφαση επιτοκίων της Fed (≈21:00 ώρα Ελλάδας) — συχνά απότομες κινήσεις σε δείκτες και ομόλογα",
              "CPI": "πληθωρισμός ΗΠΑ (≈15:30 ώρα Ελλάδας) — επηρεάζει τις προσδοκίες για επιτόκια",
              "JOBS": "έκθεση απασχόλησης ΗΠΑ (≈15:30 ώρα Ελλάδας) — επηρεάζει επιτόκια και αγορά"}

def macro_events(today):
    ev = [(d, "FOMC") for d in upcoming.fomc_dates()]
    for d, n in upcoming.bls_dates(today - dt.timedelta(days=1), today + dt.timedelta(days=3)):
        ev.append((d, "CPI" if "CPI" in n else "JOBS"))
    return [(d, k) for d, k in ev if today <= d <= today + dt.timedelta(days=1)]

def fred(sid):
    r = agent.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", headers=agent.UA)
    if not r: return []
    rows = [l.split(",") for l in r.text.strip().splitlines()[1:]]
    return [(a, float(b)) for a, b in rows if b not in (".", "")]

def yoy(series):
    """Pure. series [(date, value)] monthly -> (latest_date, yoy_now, yoy_prev)."""
    if len(series) < 14: return None
    f = lambda i: (series[i][1] / series[i - 12][1] - 1) * 100
    return series[-1][0], f(len(series) - 1), f(len(series) - 2)

def macro_readings(kind, st):
    """Best-effort: the new official reading after the release; None if not (yet) available."""
    try:
        if kind == "CPI":
            y = yoy(fred("CPIAUCSL"))
            if y and st.get("cpi") not in (None, y[0]): msg = f"CPI ετήσιος πληθωρισμός {y[1]:.1f}% (προηγούμενος {y[2]:.1f}%)"
            else: msg = None
            if y: st["cpi"] = y[0]
            return msg
        if kind == "JOBS":
            s = fred("UNRATE")
            if len(s) >= 2:
                msg = f"Ανεργία {s[-1][1]:.1f}% (προηγούμενη {s[-2][1]:.1f}%)" if st.get("unrate") not in (None, s[-1][0]) else None
                st["unrate"] = s[-1][0]; return msg
        if kind == "FOMC":
            s = fred("DFEDTARU")
            if len(s) >= 2:
                msg = f"Άνω όριο επιτοκίου Fed {s[-1][1]:.2f}% (πριν {s[-2][1]:.2f}%)" if st.get("fomc") not in (None, s[-1][0]) else None
                st["fomc"] = s[-1][0]; return msg
    except Exception as ex: print(f"[radar] macro {kind}: {type(ex).__name__}")
    return None

def macro_items(now, st):
    today = now.date(); out = []
    for d, kind in macro_events(today):
        lab = {"FOMC": "FED", "CPI": "CPI", "JOBS": "Απασχόληση"}[kind]
        if d == today + dt.timedelta(days=1) and alerts.athens(now).hour >= 17: out.append((f"macro:{d}:{kind}:pre", f"📅 <b>Αύριο {lab}</b> — {MACRO_NOTE[kind]}."))
        if d == today:
            if alerts.athens(now).hour < 12: out.append((f"macro:{d}:{kind}:day", f"📅 <b>Σήμερα {lab}</b> — {MACRO_NOTE[kind]}."))
            if now.hour >= 13:
                m = macro_readings(kind, st)
                if m: out.append((f"macro:{d}:{kind}:out", f"📊 <b>{lab}</b>: {brief.esc(m)}"))
    return out

def run(send=True, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    if alerts.is_quiet(now): print("[radar] ήσυχες ώρες"); return 0
    st = load(); items = []
    from concurrent.futures import ThreadPoolExecutor
    syms = my_symbols()
    box = {}
    def one(s):
        try: return s, scan_symbol(s, box.setdefault(s, {"analysts": st.setdefault("analysts", {})}))
        except Exception as ex: print(f"[radar] {s}: {type(ex).__name__}"); return s, []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for s, it in ex.map(one, syms): items += it
    items += macro_items(now, st)
    save(st)
    print(f"[radar] {len(syms)} μετοχές, {len(items)} σήματα")
    return alerts.send(items, header="<b>🛰️ RADAR</b>", html=True, path=alerts.STATE.replace("alert_state", "alert_state_radar")) if send and items else 0

if __name__ == "__main__":
    run()
