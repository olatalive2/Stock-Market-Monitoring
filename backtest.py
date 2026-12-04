#!/usr/bin/env python3
"""Backtest of the scanner's setups on ~5y of daily data (free Yahoo data).
Signal on close of day t -> entry at close of t+1 (conservative) -> forward return after H days.
Compared with the unconditional average of all days in the same universe.
CAVEATS: survivorship bias (today's big stocks), no costs/slippage/taxes, daily bars only, no news/LLM."""
import sys, json, math, time, statistics as st
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
import agent, scan

H = (5, 20)
T = agent.T

def history(sym):
    r = agent.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(sym)}?range=5y&interval=1d", headers=agent.UA)
    if not r: return None
    try:
        res = r.json()["chart"]["result"][0]; q = res["indicators"]["quote"][0]
        rows = [(c, v or 0) for c, v in zip(q["close"], q["volume"]) if c is not None]
        return [c for c, _ in rows], [v for _, v in rows]
    except Exception: return None

def history_with_dates(sym, rng="5y"):
    """(closes, volumes, dates) from Yahoo daily chart, or None."""
    import datetime as dt
    r = agent.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(sym)}?range={rng}&interval=1d", headers=agent.UA)
    try:
        res = r.json()["chart"]["result"][0]; q = res["indicators"]["quote"][0]
        rows = [(t, c, v or 0) for t, c, v in zip(res["timestamp"], q["close"], q["volume"]) if c is not None]
        return [c for _, c, _ in rows], [v for _, _, v in rows], [dt.datetime.fromtimestamp(t, dt.timezone.utc).date() for t, _, _ in rows]
    except Exception: return None

def features(c, v, i):
    """Same definitions as agent.analyze, evaluated at index i (needs i>=126)."""
    chg = (c[i] / c[i-1] - 1) * 100
    vavg = sum(v[i-20:i]) / 20 or 1
    vx = v[i] / vavg
    r = agent.rsi(c[:i+1])
    w = c[i-125:i+1]
    flags = []
    if abs(chg) >= T["big_move_pct"]: flags.append(("BIG_MOVE", ""))
    if vx >= T["volume_spike_x"]: flags.append(("VOLUME", ""))
    if r >= T["rsi_overbought"]: flags.append(("OVERBOUGHT", ""))
    if r <= T["rsi_oversold"]: flags.append(("OVERSOLD", ""))
    if c[i] >= max(w) * 0.995: flags.append(("NEAR_HIGH", ""))
    if c[i] <= min(w) * 1.005: flags.append(("NEAR_LOW", ""))
    return dict(flags=flags, chg=chg, vx=vx, rsi=r)

def events_for(sym, c, v):
    ev, base, last = [], {h: [] for h in H}, {}
    for i in range(126, len(c) - max(H) - 1):
        entry = c[i+1]
        fwd = {h: (c[i+1+h] / entry - 1) * 100 for h in H}
        for h in H: base[h].append(fwd[h])
        k = scan.classify(features(c, v, i))
        if k and i - last.get(k, -99) > 5:       # one event per setup per 5 days per stock
            ev.append((k, fwd)); last[k] = i
    return ev, base

def tstat(x):
    return (st.mean(x) / (st.stdev(x) / math.sqrt(len(x)))) if len(x) > 2 and st.stdev(x) > 0 else 0.0

def summarize(events, base):
    out = {}
    for h in H:
        b = base[h]; bm = st.mean(b)
        out[h] = {"baseline_mean": bm, "baseline_win": sum(x > 0 for x in b) / len(b) * 100, "n_base": len(b), "setups": {}}
        for k in ("breakout", "dip", "spike", "drop", "volume"):
            x = [f[h] for kk, f in events if kk == k]
            if len(x) < 5: continue
            out[h]["setups"][k] = dict(n=len(x), mean=st.mean(x), median=st.median(x), win=sum(a > 0 for a in x) / len(x) * 100,
                                       edge=st.mean(x) - bm, t=tstat([a - bm for a in x]))
    return out

def verdict(s):
    if s["n"] < 30: return "λίγα δείγματα"
    if abs(s["t"]) < 2: return "καμία αξιόπιστη διαφορά (θόρυβος)"
    return "πιθανό προβάδισμα" if s["edge"] > 0 else "χειρότερο από την αγορά"

def report(res, nsym):
    L = [f"Backtest ~5 έτη, {nsym} μετοχές. Είσοδος: κλείσιμο επόμενης μέρας. Edge = μέσο κέρδος setup − μέσο κέρδος όλων των ημερών.\n"]
    for h in H:
        r = res[h]; L.append(f"── Ορίζοντας {h} ημέρες | βάση: μέσο {r['baseline_mean']:+.2f}%, κερδοφόρες {r['baseline_win']:.0f}% ({r['n_base']} ημέρες)")
        for k, s in r["setups"].items():
            L.append(f"   {k:9s} n={s['n']:4d}  μέσο {s['mean']:+6.2f}%  διάμεσος {s['median']:+6.2f}%  κερδοφόρα {s['win']:3.0f}%  edge {s['edge']:+5.2f}%  t={s['t']:+.1f}  → {verdict(s)}")
        L.append("")
    L.append("ΠΡΟΣΟΧΗ: survivorship bias (σημερινές μεγάλες μετοχές), χωρίς κόστη, ημερήσια δεδομένα. t>2 ≈ στατιστικά αξιόπιστο, αλλά ΟΧΙ εγγύηση για το μέλλον.")
    return "\n".join(L)

if __name__ == "__main__":
    uni = list(scan.universe(["US"]) if "--wide" in sys.argv else scan.watchlist(["US"]))
    with ThreadPoolExecutor(max_workers=6) as ex: data = list(zip(uni, ex.map(history, uni)))
    events, base = [], {h: [] for h in H}; n = 0
    for sym, d in data:
        if not d or len(d[0]) < 300: continue
        e, b = events_for(sym, *d); events += e; n += 1
        for h in H: base[h] += b[h]
    txt = report(summarize(events, base), n)
    print(txt); open("backtest_report.txt", "w", encoding="utf-8").write(txt)
