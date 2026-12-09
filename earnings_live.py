#!/usr/bin/env python3
"""Earnings in (almost) real time for YOUR names + the default watchlist: on the day a company reports, check every ~15 min for its
8-K item 2.02 (the official results filing) and send ONE message with the EPS estimate, the first price reaction, past reactions and headlines.
Cheap: when nobody on your lists reports today the run ends after one calendar call. Informational only."""
import sys, datetime as dt
import agent, scan, userdata, upcoming, events, history, alerts, brief

STATE = alerts.STATE.replace("alert_state", "alert_state_earn")

def todays(symbols, today=None):
    today = today or dt.date.today()
    return [r for r in upcoming.earnings_day(today) if r["symbol"] in symbols]

def build_msg(row, sec_url, a, rs, heads):
    s = row["symbol"]; when = upcoming.WHEN.get(row.get("time"), "")
    L = [brief.b(f"📣 ΑΠΟΤΕΛΕΣΜΑΤΑ · {s}") + (f" ({when})" if when else "")]
    if row.get("epsForecast"): L.append(f"Εκτίμηση EPS: {brief.esc(row['epsForecast'])}" + (f" · πέρσι {brief.esc(row['lastYearEPS'])}" if row.get("lastYearEPS") else ""))
    if a: L.append(f"Τιμή τώρα: {a['price']:.2f} {a['cur']} ({a['chg']:+.1f}% σήμερα)")
    if rs: L.append(brief.esc(rs))
    L.append("Το επίσημο filing (8-K 2.02) κατατέθηκε: " + brief.link(sec_url, "SEC"))
    for t, u in heads[:2]: L.append("📰 " + (brief.link(u, t[:110]) if u else brief.esc(t[:110])))
    L.append("<i>Άνοιξε το filing για τα πραγματικά νούμερα vs εκτίμηση. Όχι επενδυτική συμβουλή.</i>")
    return "\n".join(L)

def run(send=True):
    mine = set(userdata.extra_symbols()) | {s for s in agent.CFG["watchlist"].get("US", []) if s not in ("SPY", "QQQ")}
    rows = todays(mine)
    if not rows: print("[earnings-live] κανείς δεν ανακοινώνει σήμερα"); return 0
    items = []
    for r in rows:
        s = r["symbol"]
        ev = [e for e in events.sec_events(s, days=1) if any(d.startswith("2.02") for d in e["desc"])]
        if not ev: print(f"[earnings-live] {s}: αναμένεται, δεν έχει κατατεθεί ακόμα"); continue
        a = agent.analyze(s)
        heads = [(t, agent.LINKS.get(t)) for t, _ in agent.news(s)[:2]]
        items.append((f"earn:{s}:{ev[0]['acc']}", build_msg(r, ev[0]["url"], a, history.reaction_summary(s), heads)))
    print(f"[earnings-live] {len(items)} νέα αποτελέσματα")
    return alerts.send(items, html=True, path=STATE) if send and items else 0

if __name__ == "__main__":
    run()
