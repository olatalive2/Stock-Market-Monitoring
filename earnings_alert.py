#!/usr/bin/env python3
"""Day-before earnings alert for the S&P 1500 universe (free Nasdaq calendar). Run in the evening (UTC) for the NEXT weekday.
Shows when they report, analyst EPS estimate, last year's EPS, and (if known) how the stock reacted to the last results."""
import sys, datetime as dt
import agent, scan, upcoming, universe, history

def next_weekday(d):
    d += dt.timedelta(days=1)
    while d.weekday() >= 5: d += dt.timedelta(days=1)
    return d

def build(today=None, limit=30):
    today = today or dt.date.today(); day = next_weekday(today)
    uni = universe.load(); wl = set(scan.watchlist(["US"]))
    rows = [r for r in upcoming.earnings_day(day) if r["symbol"] in uni or r["symbol"] in wl]
    TIER = {"large": 0, "mid": 1, "small": 2}
    rows.sort(key=lambda r: (r["symbol"] not in wl, TIER.get((uni.get(r["symbol"]) or {}).get("tier"), 3), r["symbol"]))
    if not rows: return ""
    L = [f"📅 Αύριο ({day.strftime('%a %d/%m')}) ανακοινώνουν αποτελέσματα {len(rows)} εταιρείες του S&P 1500\n"]
    for r in rows[:limit]:
        s = r["symbol"]; tier = (uni.get(s) or {}).get("tier", ""); when = upcoming.WHEN.get(r.get("time"), "")
        line = f"• {s}{' ★' if s in wl else ''} ({tier or 'watchlist'}) — {when}"
        if r.get("epsForecast"): line += f", εκτίμηση EPS {r['epsForecast']}" + (f" (πέρσι {r['lastYearEPS']})" if r.get("lastYearEPS") else "") + (f", {r['noOfEsts']} αναλυτές" if r.get("noOfEsts") else "")
        rs = history.reaction_summary(s)
        if rs: line += f"\n   {rs}"
        L.append(line)
    if len(rows) > limit: L.append(f"… και {len(rows) - limit} ακόμα")
    L.append("\nℹ️ Οι ημέρες αποτελεσμάτων έχουν συχνά απότομες κινήσεις και προς τις δύο κατευθύνσεις. Όχι επενδυτική συμβουλή.")
    return "\n".join(L)

if __name__ == "__main__":
    t = build()
    print(t or "Καμία ανακοίνωση αποτελεσμάτων αύριο για το universe.")
    if t and "--send" in sys.argv: agent.telegram(t)
