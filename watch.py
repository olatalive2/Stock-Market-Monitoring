#!/usr/bin/env python3
"""Real-time watcher for YOUR stocks (holdings, watchlist, symbols with a target/stop): a move >= 5% in a day,
a price target reached/approached, a stop-loss touched/approached. Each alert is sent once per day. Informational only."""
import sys
import agent, userdata, alerts

BIG = 5.0          # % day move
NEAR = 2.0         # % distance that counts as "approaching" a level

def signals(sym, a, lvl=None, hold=None, big=BIG, near=NEAR):
    """Pure. a: analysis dict (price, chg, cur). Returns [(dedupe_key, html_text)]."""
    out = []; px = a["price"]; cur = a.get("cur", "")
    if abs(a["chg"]) >= big:
        up = a["chg"] > 0
        out.append((f"move:{sym}:{'up' if up else 'dn'}", f"{'🚀' if up else '🔻'} <b>{sym}</b> {a['chg']:+.1f}% σήμερα ({px:.2f} {cur})" + (" — στο χαρτοφυλάκιό σου" if hold else "")))
    lvl = lvl or {}
    t, s = lvl.get("target"), lvl.get("stop")
    if t:
        if px >= t: out.append((f"target:{sym}:hit", f"🎯 <b>{sym}</b> έφτασε τον στόχο σου {t:g} (τιμή {px:.2f})"))
        elif (t / px - 1) * 100 <= near: out.append((f"target:{sym}:near", f"🎯 <b>{sym}</b> πλησιάζει τον στόχο {t:g} (τιμή {px:.2f}, {(t / px - 1) * 100:.1f}% ακόμα)"))
    if s:
        if px <= s: out.append((f"stop:{sym}:hit", f"🛑 <b>{sym}</b> άγγιξε το στοπ σου {s:g} (τιμή {px:.2f})"))
        elif (px / s - 1) * 100 <= near: out.append((f"stop:{sym}:near", f"🛑 <b>{sym}</b> πλησιάζει το στοπ {s:g} (τιμή {px:.2f}, {(px / s - 1) * 100:.1f}% πάνω)"))
    return out

def run(results=None, send=True):
    """results: already-analysed stocks (from scan) or None -> analyse the user's symbols now."""
    syms = userdata.extra_symbols()
    if not syms: return 0
    by = {a["sym"]: a for a in (results or []) if a["sym"] in syms}
    for s in syms:
        if s not in by:
            a = agent.analyze(s)
            if a: by[s] = a
    lv, pf = userdata.levels(), userdata.portfolio()
    items = []
    for s, a in by.items(): items += signals(s, a, lv.get(s), pf.get(s))
    print(f"[watch] {len(by)} μετοχές, {len(items)} σήματα")
    return alerts.send(items, header="<b>👁️ ΕΙΔΟΠΟΙΗΣΗ</b>", html=True) if send and items else 0

if __name__ == "__main__":
    import scan
    if "--force" not in sys.argv and not scan.market_open("US"): print("Η αγορά ΗΠΑ είναι κλειστή."); sys.exit(0)
    run()
