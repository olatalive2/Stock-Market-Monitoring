#!/usr/bin/env python3
"""Weekly market review: indices, sectors, macro assets, breadth, movers, filings, headlines. Free sources only.
Prints a data report (and sends it to Telegram with --send). Not investment advice."""
import sys, json, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
import feedparser
import agent, scan, events, fundamentals, llm

INDEX = {"SPY": "S&P 500", "QQQ": "Nasdaq 100", "DIA": "Dow Jones", "IWM": "Russell 2000 (μικρές)", "GD.AT": "Γενικός Δείκτης Αθήνας", "^STOXX50E": "Euro Stoxx 50"}
SECTOR = {"XLK": "Τεχνολογία", "XLC": "Επικοινωνίες", "XLY": "Καταναλωτικά (κυκλικά)", "XLP": "Καταναλωτικά (βασικά)", "XLF": "Χρηματοπιστωτικά",
          "XLV": "Υγεία", "XLE": "Ενέργεια", "XLI": "Βιομηχανία", "XLB": "Υλικά", "XLU": "Κοινή ωφέλεια", "XLRE": "Real estate"}
MACRO = {"^VIX": "VIX (φόβος)", "^TNX": "Απόδοση 10ετούς ΗΠΑ (%)", "GC=F": "Χρυσός", "CL=F": "Πετρέλαιο WTI", "BTC-USD": "Bitcoin", "DX-Y.NYB": "Δολάριο (DXY)"}

def hist(sym):
    r = agent.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(sym)}?range=1y&interval=1d", headers=agent.UA)
    try:
        res = r.json()["chart"]["result"][0]; q = res["indicators"]["quote"][0]
        rows = [(t, c) for t, c in zip(res["timestamp"], q["close"]) if c is not None]
        return [c for _, c in rows], [dt.datetime.fromtimestamp(t, dt.timezone.utc).date() for t, _ in rows]
    except Exception: return None

def rets(c):
    f = lambda n: (c[-1] / c[-1-n] - 1) * 100 if len(c) > n else None
    ma50 = sum(c[-50:]) / 50 if len(c) >= 50 else None
    return dict(last=c[-1], w=f(5), m=f(21), q=f(63), y=f(len(c)-1) if len(c) > 200 else None, from_high=(c[-1] / max(c) - 1) * 100,
                above50=(c[-1] > ma50) if ma50 else None)

def fmt(x, p="{:+.1f}%"): return "n/a" if x is None else p.format(x)

def gather(symbols):
    with ThreadPoolExecutor(max_workers=6) as ex: out = list(ex.map(hist, symbols))
    return {s: (rets(h[0]), h) for s, h in zip(symbols, out) if h and len(h[0]) > 30}

def headlines(q, n=8):
    feed = feedparser.parse(f"https://news.google.com/rss/search?q={quote(q)}+when:7d&hl=en-US&gl=US&ceid=US:en")
    return [e.title for e in feed.entries[:n]]

def prev_week(c): return (c[-6] / c[-11] - 1) * 100 if len(c) > 11 else None

def build():
    """Returns (summary_html, details_text). Summary = tables you can read in 30 seconds; details = fundamentals, filings, headlines."""
    import brief
    uni = scan.watchlist(["US"])
    data = gather(list(INDEX) + list(SECTOR) + list(MACRO) + list(uni))
    def table(title, m, w=22):
        L = [f"{'':<{w}} {'Εβδ':>6} {'Προηγ':>6} {'Μήνας':>6} {'12μ':>6}"]
        for s, name in m.items():
            if s in data:
                r = data[s][0]; pw = prev_week(data[s][1][0])
                L.append(f"{name[:w]:<{w}} {fmt(r['w'], '{:+.1f}%'):>6} {fmt(pw, '{:+.1f}%'):>6} {fmt(r['m'], '{:+.1f}%'):>6} {fmt(r['y'], '{:+.0f}%'):>6}")
        return brief.b(title) + "\n" + brief.pre(L)
    short = lambda m: {k: v.replace(" (κυκλικά)", " κυκλ.").replace(" (βασικά)", " βασ.").split(" (")[0] for k, v in m.items()}
    S = [brief.b(f"📅 ΕΒΔΟΜΑΔΙΑΙΑ ΑΝΑΣΚΟΠΗΣΗ · {dt.date.today().strftime('%d/%m/%Y')}"),
         table("🏛️ ΔΕΙΚΤΕΣ", short(INDEX)), table("🧭 ΚΛΑΔΟΙ ΗΠΑ", short(SECTOR)), table("🌍 ΜΑΚΡΟ", short(MACRO))]
    stocks = {s: data[s][0] for s in uni if s in data}
    up = sum(1 for r in stocks.values() if r["w"] is not None and r["w"] > 0)
    a50 = sum(1 for r in stocks.values() if r["above50"])
    n = max(len(stocks), 1)
    S.append(brief.b("📊 ΕΥΡΟΣ ΑΓΟΡΑΣ") + f"\n{up}/{n} μετοχές ανέβηκαν την εβδομάδα · {a50/n*100:.0f}% πάνω από τον μέσο όρο 50 ημερών")
    rk = sorted(stocks.items(), key=lambda x: x[1]["w"] or 0, reverse=True)
    L = ["Κορυφαίες            Χειρότερες"]
    for (s1, r1), (s2, r2) in zip(rk[:6], rk[::-1][:6]):
        L.append(f"{s1:<6}{r1['w']:>+7.1f}%       {s2:<6}{r2['w']:>+7.1f}%")
    S.append(brief.b("🏆 ΜΕΤΟΧΕΣ ΕΒΔΟΜΑΔΑΣ") + "\n" + brief.pre(L))
    dips = sorted([(s, r) for s, r in stocks.items() if r["from_high"] < -20], key=lambda x: x[1]["from_high"])[:10]
    if dips: S.append(brief.b("🛒 ΜΑΚΡΙΑ ΑΠΟ ΥΨΗΛΟ 12ΜΗΝΟΥ") + "\n" + " · ".join(f"{s} {r['from_high']:.0f}%" for s, r in dips))
    try:                                              # your portfolio vs the market this week
        import userdata; pf = userdata.portfolio()
        vals = {s: (h["shares"] * data[s][0]["last"], data[s][0]["w"]) for s, h in pf.items() if h.get("shares") and s in data and data[s][0]["w"] is not None}
        if vals:
            tv = sum(v for v, _ in vals.values()); pw = sum(v * w_ for v, w_ in vals.values()) / tv; sw = data["SPY"][0]["w"]
            S.insert(1, brief.b("💼 ΤΟ ΧΑΡΤΟΦΥΛΑΚΙΟ ΣΟΥ ΑΥΤΗΝ ΤΗΝ ΕΒΔΟΜΑΔΑ") + f"\n{pw:+.1f}% vs S&P {sw:+.1f}% → " + ("πάνω από την αγορά" if pw > sw else "κάτω από την αγορά"))
    except Exception as ex: print(f"[weekly] portfolio skipped: {type(ex).__name__}")
    try:
        import journal; il = journal.idea_line()
        if il: S.append(brief.esc(il))
    except Exception: pass
    # ---- details (plain) ----
    L = []
    rows = []
    for s, mk in uni.items():
        if mk != "US" or s not in stocks or s in ("SPY", "QQQ"): continue
        m = fundamentals.get_metrics(s, stocks[s]["last"])
        if m: rows.append((s, m))
    L.append("🧾 ΘΕΜΕΛΙΩΔΗ (ετήσια SEC, κορυφαία ανάπτυξη εσόδων):")
    for s, m in sorted(rows, key=lambda x: -(x[1].get("rev_growth") or -999))[:12]:
        nt, fl = fundamentals.notes(m); L.append(f"   {s:6s} {nt}" + (f"  ⚠️ {', '.join(fl)}" if fl else ""))
    loss = [s for s, m in rows if not m.get("profitable")]
    if loss: L.append("   Ζημιογόνες: " + ", ".join(loss))
    L.append("")
    ev = []
    for s, mk in uni.items():
        if mk == "US" and s not in ("SPY", "QQQ"): ev += events.sec_events(s, days=7)
    crit = [e for e in ev if e["sev"] == "critical"]
    L.append(f"📄 ΓΕΓΟΝΟΤΑ SEC (8-K) εβδομάδας: {len(ev)} σημαντικά, {len(crit)} κρίσιμα")
    for e in crit: L.append(f"   🚨 {e['sym']} {e['date']}: " + "; ".join(e["desc"]))
    for e in [e for e in ev if any(d.startswith(("1.01", "2.01", "1.02")) for d in e["desc"])][:12]: L.append(f"   🤝 {e['sym']} {e['date']}: " + "; ".join(e["desc"]))
    L.append("")
    L.append("📰 ΤΙΤΛΟΙ ΕΒΔΟΜΑΔΑΣ")
    for q in ("Wall Street stocks week Fed inflation", "stock market rally selloff this week", "Athens Stock Exchange week"):
        for t in headlines(q, 5): L.append(f"   • {t[:140]}")
        time.sleep(0.3)
    details = "\n".join(L)
    view = llm.commentary(strip_for_llm(S) + "\n" + details)
    if view: S.append(brief.b("🧠 ΑΝΑΛΥΣΗ (Gemini, μόνο από τα δεδομένα)") + "\n" + "\n".join(f"• {brief.esc(x)}" for x in view))
    S.append("ℹ️ Δεδομένα με καθυστέρηση. Όχι επενδυτική συμβουλή.")
    return "\n\n".join(S), details

def strip_for_llm(S): return agent.strip_tags("\n\n".join(S))

if __name__ == "__main__":
    summary, details = build()
    plain = agent.strip_tags(summary) + "\n\n" + details
    print(plain)
    open("weekly_report.txt", "w", encoding="utf-8").write(plain)
    if "--send" in sys.argv:
        ok = agent.telegram(summary, html=True)
        ok = agent.telegram(details) and ok
        if not ok: sys.exit(1)
