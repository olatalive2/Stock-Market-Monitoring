#!/usr/bin/env python3
"""💼 Portfolio report for the holdings you registered (Telegram: /hold AAPL 10 150). Informational only.
Compact HTML summary (value, day/5-day move vs S&P, weights, P/L, your targets & stops, sector concentration) + a details text per holding."""
import sys, datetime as dt
import agent, userdata, llm, upcoming, analysts, brief

DAY_DROP, HIGH_DROP, CONC = -5.0, -20.0, 30.0

def sector_of(sym):
    try:
        import universe
        return (universe.load().get(sym) or {}).get("sector") or "Άλλο"
    except Exception: return "Άλλο"

def summarize(pf, res, spy=None, lv=None, sector=sector_of):
    """Pure: numbers for the summary. res: {sym: analysis}. Returns dict(rows, total, day, d5, spy_day, spy5, pl, conc)."""
    lv = lv or {}; rows = []; tv = tc = 0.0
    for s, h in pf.items():
        a = res.get(s)
        if not a: continue
        sh, cost = h.get("shares"), h.get("cost")
        val = (sh or 0) * a["price"]; tv += val
        if sh and cost: tc += sh * cost
        rows.append(dict(sym=s, val=val, price=a["price"], chg=a["chg"], chg5=a["chg5"], pl=(a["price"] / cost - 1) * 100 if cost else None,
                         target=(lv.get(s) or {}).get("target"), stop=(lv.get(s) or {}).get("stop"), has_sh=bool(sh)))
    w = tv or 1
    for r in rows: r["w"] = r["val"] / w * 100 if tv else None
    valued = [r for r in rows if r["has_sh"]]
    day = sum(r["val"] * r["chg"] for r in valued) / w if tv else None
    d5 = sum(r["val"] * r["chg5"] for r in valued) / w if tv else None
    conc = {}
    for r in valued: conc[sector(r["sym"])] = conc.get(sector(r["sym"]), 0) + r["val"] / w * 100
    return dict(rows=rows, total=tv, cost=tc, day=day, d5=d5, spy_day=spy["chg"] if spy else None, spy5=spy["chg5"] if spy else None,
                pl=(tv / tc - 1) * 100 if tc and tv else None, conc={k: v for k, v in conc.items() if v >= CONC})

def table(sm):
    L = ["Μετοχή   Βάρος   Ημ.    P/L  Στόχος/Στοπ"]
    for r in sorted(sm["rows"], key=lambda r: -r["val"]):
        lv = (f"{r['target']:g}" if r["target"] else "–") + "/" + (f"{r['stop']:g}" if r["stop"] else "–")
        L.append(f"{r['sym'][:7]:<7} {(f'{r['w']:.0f}%' if r['w'] is not None and r['has_sh'] else '–'):>5} {r['chg']:>+6.1f}% {(f'{r['pl']:+.0f}%' if r['pl'] is not None else '–'):>6}  {lv}")
    return L

def summary_html(pf, res, spy, lv, flags, sector=sector_of):
    sm = summarize(pf, res, spy, lv, sector)
    head = [brief.b(f"💼 ΧΑΡΤΟΦΥΛΑΚΙΟ · {dt.date.today().strftime('%d/%m')}")]
    if sm["total"]:
        t = f"Αξία ≈ {sm['total']:,.0f}"
        if sm["day"] is not None: t += f" · σήμερα {sm['day']:+.1f}%" + (f" (S&P {sm['spy_day']:+.1f}%)" if sm["spy_day"] is not None else "")
        if sm["d5"] is not None and sm["spy5"] is not None: t += f"\n5 ημέρες {sm['d5']:+.1f}% vs S&P {sm['spy5']:+.1f}% → " + ("πάνω από την αγορά" if sm["d5"] > sm["spy5"] else "κάτω από την αγορά")
        if sm["pl"] is not None: t += f"\nΣυνολικά από το κόστος σου {sm['pl']:+.1f}%"
        head.append(brief.esc(t))
    out = ["\n".join(head), brief.pre(table(sm))]
    if sm["conc"]: out.append("⚠️ " + brief.esc("Συγκέντρωση: " + ", ".join(f"{k} {v:.0f}%" for k, v in sm["conc"].items()) + f" του χαρτοφυλακίου (πάνω από {CONC:.0f}%)"))
    if flags: out.append(brief.b("🚨 ΠΡΟΣΟΧΗ") + "\n" + "\n".join("• " + brief.esc(f) for f in flags))
    return "\n\n".join(x for x in out if x)

def build(send=False):
    """Returns (summary_html, details_text). summary is '' when there are no holdings."""
    pf = userdata.portfolio()
    if not pf: return "", "💼 Δεν έχεις καταχωρήσει μετοχές. Στείλε στο bot π.χ. /hold AAPL 10 150  (μετοχή, τεμάχια, μέση τιμή αγοράς — τα δύο τελευταία προαιρετικά)."
    res = {}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as ex:
        for s, a in zip(list(pf) + ["SPY"], ex.map(agent.analyze, list(pf) + ["SPY"])):
            if a: res[s] = a
    spy = res.pop("SPY", None)
    news = {s: agent.news(s) for s in res}
    ai = llm.analyze_news({s: [t for t, _ in n] for s, n in news.items()})
    L = []; flags = []
    for s, h in pf.items():
        a = res.get(s)
        if not a: L.append(f"⚠️ {s}: δεν βρέθηκαν δεδομένα"); continue
        L.append(f"▪️ {s}  {a['price']:.2f} {a['cur']}  ({a['chg']:+.1f}% σήμερα · 20ημ {a['chg20']:+.1f}% · τάση {a['trend']})")
        L.append(f"   {a['from_high']:.0f}% από το υψηλό 6 μηνών · RSI {a['rsi']:.0f}")
        e = ai.get(s) or {}
        if e.get("summary"): L.append(f"   🤖 {e['summary']} [{e.get('event')}, ρίσκο {e.get('risk')}]")
        ne = upcoming.next_earnings(s, horizon=14)
        if ne:
            L.append(f"   ⏰ Αποτελέσματα {ne[0].strftime('%d/%m')} ({ne[1]})"); flags.append(f"{s}: αποτελέσματα στις {ne[0].strftime('%d/%m')}")
            try:
                import history; rs = history.reaction_summary(s)
                if rs: L.append("   " + rs)
            except Exception: pass
        ad = analysts.target(s, a["price"])
        if ad: L.append("   🎓 " + analysts.line(ad))
        for t, tags in ([t for t in news[s] if t[1]][:1] or news[s][:1]):
            L.append(f"   📰 {t[:120]}" + (f"\n      🔗 {agent.LINKS[t]}" if agent.LINKS.get(t) else ""))
        L.append("")
        if a["chg"] <= DAY_DROP: flags.append(f"{s}: πτώση {a['chg']:.1f}% σήμερα")
        if a["from_high"] <= HIGH_DROP: flags.append(f"{s}: {a['from_high']:.0f}% κάτω από το υψηλό")
        if e.get("risk") == "high": flags.append(f"{s}: ρίσκο ειδήσεων ΥΨΗΛΟ")
    L.append("ℹ️ Ενημερωτικό εργαλείο, όχι επενδυτική συμβουλή. Οι αποφάσεις είναι δικές σου.")
    return summary_html(pf, res, spy, userdata.levels(), flags), "\n".join(L)

if __name__ == "__main__":
    s, d = build(); print(s or d); print(d if s else "")
    if "--send" in sys.argv and s: ok = agent.telegram(s, html=True); ok = agent.telegram(d) and ok; sys.exit(0 if ok else 1)
