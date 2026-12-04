#!/usr/bin/env python3
"""Fast scanner (tier 1): prices/volume for the whole universe, only while a market is open.
Only NEW candidates go to the deep step (news + SEC + one batched LLM call) and trigger an alert.
Free sources only. Not investment advice."""
import json, os, sys, datetime as dt
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor
import agent, llm, score as sc, fundamentals

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
SC = agent.CFG.get("scan", {})

def market_open(market, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    tz, o, c = {"US": ("America/New_York", (9, 30), (16, 5)),
                "ATHENS": ("Europe/Athens", (10, 0), (17, 30))}[market]
    t = now.astimezone(ZoneInfo(tz))
    if t.weekday() >= 5: return False
    return o <= (t.hour, t.minute) <= c

def universe(markets):
    out = {}
    for src in (agent.CFG["watchlist"], agent.CFG.get("scan_universe", {})):
        for mkt, syms in src.items():
            if mkt in markets:
                for s in syms: out.setdefault(s, mkt)
    return out

def classify(a):
    kinds = {k for k, _ in a["flags"]}
    if "NEAR_HIGH" in kinds and a["vx"] >= SC.get("min_volume_x_for_breakout", 1.5) and a["chg"] > 0: return "breakout"
    if ("OVERSOLD" in kinds or "NEAR_LOW" in kinds) and a["chg"] < 0 and (a["vx"] >= 1.5 or "BIG_MOVE" in kinds): return "dip"
    if "BIG_MOVE" in kinds: return "spike" if a["chg"] > 0 else "drop"
    if "VOLUME" in kinds: return "volume"
    return None

def load_state(today):
    try: st = json.load(open(STATE))
    except Exception: st = {}
    return {d: v for d, v in st.items() if d == today}

def new_candidates(results, state_day):
    """Pure: pick candidates not yet alerted today for the same setup type."""
    out = []
    for a in results:
        k = classify(a)
        if k and k not in state_day.get(a["sym"], []):
            a["setup"] = k; out.append(a)
    return sorted(out, key=lambda x: -abs(x["chg"]))[: SC.get("max_deep_per_run", 12)]

ICON = {"breakout": "🚀", "dip": "🛒", "spike": "📈", "drop": "📉", "volume": "🔊"}
NAME = {"breakout": "breakout", "dip": "πτώση/πιθανή ευκαιρία", "spike": "απότομη άνοδος", "drop": "απότομη πτώση", "volume": "ασυνήθιστος όγκος"}

def deep(cands):
    for a in cands:
        a["news"] = agent.news(a["sym"])
        a["filings"] = agent.sec_filings(a["sym"]) if a["market"] == "US" else []
    ai = llm.analyze_news({a["sym"]: [t for t, _ in a["news"]] for a in cands})
    msgs = []
    for a in cands:
        L = ai.get(a["sym"]) or {}
        fm = fundamentals.get_metrics(a["sym"], a["price"]) if a["market"] == "US" else None
        a["fund_pts"] = fundamentals.quality_points(fm) if fm else 0
        a["score"], _ = sc.score(a, L or None)
        m = [f"{ICON[a['setup']]} {a['sym']} {a['price']:.2f} {a['cur']} ({a['chg']:+.1f}%) — {NAME[a['setup']]}",
             f"   Score {a['score']} {sc.label(a['score'])} | RSI {a['rsi']:.0f} | όγκος x{a['vx']:.1f} | τάση {a['trend']}"]
        if L.get("summary"): m.append(f"   🤖 {L['summary']} [{L.get('event')}, ρίσκο {L.get('risk')}]")
        if fm:
            fn, ff = fundamentals.notes(fm)
            if fn: m.append(f"   📊 {fn}" + (f"  ⚠️ {', '.join(ff)}" if ff else ""))
        for f in sorted({(f[0], f[1]) for f in a["filings"] if f[0] != "4"}):
            m.append(f"   📄 SEC {f[0]} ({f[1]})")
        for title, tags in [t for t in a["news"] if t[1]][:2] or a["news"][:1]:
            m.append(f"   📰 {title[:130]}")
        msgs.append("\n".join(m))
    return msgs

def main(force=False):
    now = dt.datetime.now(dt.timezone.utc); today = now.date().isoformat()
    try:   # instant corporate-event detector: runs every scan, even when markets are closed
        import events
        events.filings_check([s for s, m in universe(["US"]).items() if s not in ("SPY", "QQQ")])
    except Exception as ex: print(f"[filings] skipped: {type(ex).__name__}: {ex}")
    open_m = [m for m in ("US", "ATHENS") if force or market_open(m, now)]
    if not open_m: print("Αγορές κλειστές — τέλος."); return 0
    uni = universe(open_m)
    def one(item):
        sym, mkt = item
        a = agent.analyze(sym)
        if a: a["market"] = mkt
        return a
    with ThreadPoolExecutor(max_workers=6) as ex: results = [a for a in ex.map(one, uni.items()) if a]
    print(f"Σκαναρίστηκαν {len(results)}/{len(uni)} ({', '.join(open_m)})")
    st = load_state(today); day = st.setdefault(today, {})
    cands = new_candidates(results, day)
    print(f"Νέοι υποψήφιοι: {[(a['sym'], a['setup']) for a in cands]}")
    if cands:
        msgs = deep(cands)
        text = f"🔎 Scan {now.strftime('%H:%M')} UTC\n\n" + "\n\n".join(msgs) + "\n\nℹ️ Όχι επενδυτική συμβουλή. Δεδομένα με καθυστέρηση."
        print(text); agent.telegram(text)
        for a in cands: day.setdefault(a["sym"], []).append(a["setup"])
    json.dump(st, open(STATE, "w"))
    return 0

if __name__ == "__main__":
    sys.exit(main(force="--force" in sys.argv))
