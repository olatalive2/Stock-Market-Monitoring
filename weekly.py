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

def build():
    L = [f"📅 Εβδομαδιαία ανασκόπηση αγοράς — {dt.date.today().isoformat()}\n"]
    uni = scan.universe(["US", "ATHENS"])
    data = gather(list(INDEX) + list(SECTOR) + list(MACRO) + list(uni))
    def block(title, m, unit=""):
        L.append(title)
        for s, name in m.items():
            if s in data:
                r = data[s][0]
                L.append(f"   {name:28s} {r['last']:>10.2f}{unit}  εβδ {fmt(r['w']):>7}  μήνας {fmt(r['m']):>7}  3μηνο {fmt(r['q']):>7}  12μηνο {fmt(r['y']):>7}  από υψηλό {fmt(r['from_high'])}")
        L.append("")
    block("🏛️ ΔΕΙΚΤΕΣ", INDEX); block("🧭 ΚΛΑΔΟΙ ΗΠΑ", SECTOR); block("🌍 ΜΑΚΡΟ / ΑΛΛΑ ΠΕΡΙΟΥΣΙΑΚΑ", MACRO)
    # sector ranking
    sec = sorted([(data[s][0]["w"], SECTOR[s], data[s][0]["m"]) for s in SECTOR if s in data], reverse=True)
    L.append("   Καλύτεροι κλάδοι εβδομάδας: " + ", ".join(f"{n} {w:+.1f}%" for w, n, _ in sec[:3]))
    L.append("   Χειρότεροι: " + ", ".join(f"{n} {w:+.1f}%" for w, n, _ in sec[-3:]) + "\n")
    # breadth + movers
    stocks = {s: data[s][0] for s in uni if s in data}
    up = sum(1 for r in stocks.values() if r["w"] is not None and r["w"] > 0)
    a50 = sum(1 for r in stocks.values() if r["above50"])
    L.append(f"📊 ΕΥΡΟΣ ΑΓΟΡΑΣ ({len(stocks)} μετοχές): {up} ανέβηκαν / {len(stocks)-up} έπεσαν στην εβδομάδα · {a50} πάνω από τον μέσο όρο 50 ημερών ({a50/len(stocks)*100:.0f}%)\n")
    spy_w = data.get("SPY", ({"w": 0},))[0]["w"] or 0
    rk = sorted(stocks.items(), key=lambda x: x[1]["w"] or 0, reverse=True)
    L.append("🟢 Κορυφαίες εβδομάδας: " + ", ".join(f"{s} {r['w']:+.1f}%" for s, r in rk[:8]))
    L.append("🔴 Χειρότερες εβδομάδας: " + ", ".join(f"{s} {r['w']:+.1f}%" for s, r in rk[-8:][::-1]))
    dips = [(s, r) for s, r in stocks.items() if r["m"] is not None and r["from_high"] < -20]
    L.append("🛒 Μακριά από υψηλό 12μήνου (<-20%): " + ", ".join(f"{s} {r['from_high']:.0f}%" for s, r in sorted(dips, key=lambda x: x[1]['from_high'])[:12]) + "\n")
    # fundamentals snapshot for US names
    L.append("🧾 ΘΕΜΕΛΙΩΔΗ (ΗΠΑ, ετήσια SEC):")
    rows = []
    for s, mk in uni.items():
        if mk != "US" or s not in stocks or s in ("SPY", "QQQ"): continue
        m = fundamentals.get_metrics(s, stocks[s]["last"])
        if m: rows.append((s, m))
    for s, m in sorted(rows, key=lambda x: -(x[1].get("rev_growth") or -999))[:12]:
        n, fl = fundamentals.notes(m); L.append(f"   {s:6s} {n}" + (f"  ⚠️ {', '.join(fl)}" if fl else ""))
    L.append("   … ζημιογόνες: " + ", ".join(s for s, m in rows if not m.get("profitable")) if any(not m.get("profitable") for _, m in rows) else "")
    L.append("")
    # filings this week
    ev = []
    for s, mk in uni.items():
        if mk == "US" and s not in ("SPY", "QQQ"): ev += events.sec_events(s, days=7)
    crit = [e for e in ev if e["sev"] == "critical"]
    L.append(f"📄 ΓΕΓΟΝΟΤΑ SEC (8-K) εβδομάδας: {len(ev)} σημαντικά, {len(crit)} κρίσιμα")
    for e in crit: L.append(f"   🚨 {e['sym']} {e['date']}: " + "; ".join(e["desc"]))
    deals = [e for e in ev if any(d.startswith(("1.01", "2.01", "1.02")) for d in e["desc"])]
    for e in deals[:12]: L.append(f"   🤝 {e['sym']} {e['date']}: " + "; ".join(e["desc"]))
    L.append("")
    # headlines
    L.append("📰 ΤΙΤΛΟΙ ΕΒΔΟΜΑΔΑΣ")
    for q in ("Wall Street stocks week Fed inflation", "stock market rally selloff this week", "Athens Stock Exchange week"):
        for t in headlines(q, 6): L.append(f"   • {t[:150]}")
        time.sleep(0.3)
    body = "\n".join(L)
    view = llm.commentary(body)
    if view:
        body += "\n\n🧠 ΑΝΑΛΥΣΗ (Gemini, βασισμένη μόνο στα παραπάνω δεδομένα)\n" + "\n".join(f"   {x}" for x in view)
    return body + "\n\nℹ️ Δεδομένα με καθυστέρηση. Όχι επενδυτική συμβουλή."

if __name__ == "__main__":
    txt = build(); print(txt)
    open("weekly_report.txt", "w", encoding="utf-8").write(txt)
    if "--send" in sys.argv: agent.telegram(txt)
