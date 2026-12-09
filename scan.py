#!/usr/bin/env python3
"""Fast scanner (tier 1): prices/volume for the whole universe, only while a market is open.
Only NEW candidates go to the deep step (news + SEC + one batched LLM call) and trigger an alert.
Free sources only. Not investment advice."""
import json, os, sys, datetime as dt
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor
import agent, llm, score as sc, fundamentals
import universe as lists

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

def watchlist(markets):
    """Deep-coverage names (config watchlist + extras): briefing, news radar, history DB."""
    out = {}
    for src in (agent.CFG["watchlist"], agent.CFG.get("scan_universe", {})):
        for mkt, syms in src.items():
            if mkt in markets:
                for s in syms: out.setdefault(s, mkt)
    return out

def universe(markets):
    """Wide net: watchlist + S&P 500/400/600 (large/mid/small caps), US only."""
    out = watchlist(markets)
    if "US" in markets:
        for s in lists.load(): out.setdefault(s, "US")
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
        if a.get("price", 99) < SC.get("min_price", 3.0): continue                   # skip penny stocks
        k = classify(a)
        # on a wide universe a "big move" must also be unusual for THAT stock (z-score vs its own 60-day volatility)
        if k in ("spike", "drop", "volume") and a.get("z") is not None and abs(a.get("z", 99)) < SC.get("z_min", 2.5): continue
        if k and k not in state_day.get(a["sym"], []):
            a["setup"] = k; out.append(a)
    return sorted(out, key=lambda x: -abs(x.get("z", 0)) - abs(x["chg"]) / 4)

ICON = {"breakout": "🚀", "dip": "🛒", "spike": "📈", "drop": "📉", "volume": "🔊"}
NAME = {"breakout": "breakout", "dip": "πτώση/πιθανή ευκαιρία", "spike": "απότομη άνοδος", "drop": "απότομη πτώση", "volume": "ασυνήθιστος όγκος"}

TIER = {"large": "large cap", "mid": "mid cap", "small": "small cap"}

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
        tier = TIER.get((lists.load().get(a["sym"]) or {}).get("tier", ""), "")
        m = [f"{ICON[a['setup']]} {a['sym']}{' · ' + tier if tier else ''} {a['price']:.2f} {a['cur']} ({a['chg']:+.1f}%) — {NAME[a['setup']]}",
             f"   Score {a['score']} {sc.label(a['score'])} | RSI {a['rsi']:.0f} | όγκος x{a['vx']:.1f} | τάση {a['trend']}"]
        if L.get("summary"): m.append(f"   🤖 {L['summary']} [{L.get('event')}, ρίσκο {L.get('risk')}]")
        if fm:
            fn, ff = fundamentals.notes(fm)
            if fn: m.append(f"   📊 {fn}" + (f"  ⚠️ {', '.join(ff)}" if ff else ""))
        if a["market"] == "US":
            try:
                import upcoming, history
                ne = upcoming.next_earnings(a["sym"])
                if ne:
                    days = (ne[0] - dt.date.today()).days
                    m.append(f"   ⏰ Αποτελέσματα {'ΣΗΜΕΡΑ' if days == 0 else 'σε ' + str(days) + ' μέρες'} ({ne[0].strftime('%d/%m')}, {ne[1]}) — αυξημένη αβεβαιότητα")
                m += history.quick_profile(a["sym"])
                import analysts, ideas
                ad = analysts.target(a["sym"], a["price"])
                if ad: m.append("   🎓 " + analysts.line(ad))
                a["fund"], a["llm"] = fm, (L or None)
                ok, pro, risks, kind = ideas.checks(dict(a, fund=fm))
                if ok:
                    m.append(f"   💡 Περνά το checklist ιδεών ({'τάση' if kind == 'trend' else 'πτώση σε υγιή εταιρεία'})" + (" · ⚠ " + "; ".join(risks[:2]) if risks else "") + " — ιδέα για μελέτη, όχι εντολή αγοράς")
                    try:
                        import journal; journal.log(f"idea:wide:{kind}", a["sym"], f"score {a['score']}")
                    except Exception: pass
            except Exception as ex: print(f"[profile] {a['sym']}: {type(ex).__name__}")
        fl = sorted({(f[0], f[1]) for f in a["filings"] if f[0] != "4"})
        for f in fl: m.append(f"   📄 SEC {f[0]} ({f[1]})")
        if fl:
            cik = agent.cik_map().get(a["sym"])
            if cik: m.append(f"   🔗 https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&owner=include&count=10")
        for title, tags in [t for t in a["news"] if t[1]][:2] or a["news"][:1]:
            m.append(f"   📰 {title[:130]}" + (f"\n      🔗 {agent.LINKS[title]}" if agent.LINKS.get(title) else ""))
        msgs.append("\n".join(m))
    return msgs

def regime(results):
    """One-line market context so a single stock's move can be read against the whole market."""
    spy = next((a for a in results if a["sym"] == "SPY"), None)
    up = sum(1 for a in results if a["chg"] > 0); n = len(results) or 1
    vix = agent.prices("^VIX")
    parts = []
    if spy: parts.append(f"S&P 500 (SPY) {spy['chg']:+.1f}% σήμερα, τάση {spy['trend']}")
    parts.append(f"{up/n*100:.0f}% των μετοχών ανεβαίνουν")
    if vix: parts.append(f"VIX {vix[0][-1]:.1f} ({'υψηλός φόβος' if vix[0][-1] >= 25 else 'ήρεμη αγορά' if vix[0][-1] < 17 else 'μέτρια αβεβαιότητα'})")
    return "🌐 " + " · ".join(parts)

def main(force=False):
    now = dt.datetime.now(dt.timezone.utc); today = now.date().isoformat()
    import alerts
    if not alerts.is_quiet(now):
        try:   # instant corporate-event detector: runs every scan, even when markets are closed
            import events
            events.filings_check([s for s in universe(["US"]) if s not in ("SPY", "QQQ")])
        except Exception as ex: print(f"[filings] skipped: {type(ex).__name__}: {ex}")
    open_m = [m for m in ("US", "ATHENS") if force or market_open(m, now)]
    if not open_m: print("Αγορές κλειστές — τέλος."); return 0
    uni = universe(open_m)
    def one(item):
        sym, mkt = item
        a = agent.analyze(sym)
        if a: a["market"] = mkt
        return a
    with ThreadPoolExecutor(max_workers=8) as ex: results = [a for a in ex.map(one, uni.items()) if a]
    print(f"Σκαναρίστηκαν {len(results)}/{len(uni)} ({', '.join(open_m)})")
    try:
        import watch; watch.run(results)                       # your holdings/watchlist: ≥5% moves, targets, stops
    except Exception as ex: print(f"[watch] skipped: {type(ex).__name__}: {ex}")
    if alerts.is_quiet(now): print("[scan] ήσυχες ώρες — δεν στέλνω νέα alerts (θα φανούν το πρωί αν ισχύουν)"); return 0
    st = load_state(today); day = st.setdefault(today, {})
    allc = new_candidates(results, day)
    cands, rest = allc[: SC.get("max_deep_per_run", 12)], allc[SC.get("max_deep_per_run", 12):]
    print(f"Νέοι υποψήφιοι: {len(allc)} (βαθιά ανάλυση: {[(a['sym'], a['setup']) for a in cands]})")
    if cands:
        msgs = deep(cands)
        more = ("\n\nΑκόμα " + str(len(rest)) + " υποψήφιοι (χωρίς βαθιά ανάλυση): " + ", ".join(f"{a['sym']} {a['chg']:+.0f}%" for a in rest[:20])) if rest else ""
        text = f"🔎 Scan {now.strftime('%H:%M')} UTC · {len(results)} μετοχές S&P 1500\n{regime(results)}\n\n" + "\n┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n".join(msgs) + more + "\n\nℹ️ Όχι επενδυτική συμβουλή. Δεδομένα με καθυστέρηση."
        print(text); agent.telegram(text)
        for a in allc: day.setdefault(a["sym"], []).append(a["setup"])
        try:
            import journal; journal.log_many([(f"scan:{a['setup']}", a["sym"], f"{a['chg']:+.1f}% z={a.get('z', 0):.1f}") for a in allc])
        except Exception: pass
    json.dump(st, open(STATE, "w"))
    return 0

if __name__ == "__main__":
    sys.exit(main(force="--force" in sys.argv))
