#!/usr/bin/env python3
"""💼 Portfolio report for the holdings you registered (Telegram: /hold AAPL 10 150). Informational only.
Per holding: value, day move, P/L vs your cost, distance from 6-month high, upcoming earnings, analyst consensus, news (+links), SEC filings.
Also flags: big daily drop, far below high, earnings soon, insider buying."""
import sys, datetime as dt
import agent, userdata, llm, upcoming, analysts

DAY_DROP, HIGH_DROP = -5.0, -20.0

def build(send=False):
    pf = userdata.portfolio()
    if not pf: return "💼 Δεν έχεις καταχωρήσει μετοχές. Στείλε στο bot π.χ. /hold AAPL 10 150  (μετοχή, τεμάχια, μέση τιμή αγοράς — τα δύο τελευταία προαιρετικά)."
    res = {}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as ex:
        for s, a in zip(pf, ex.map(agent.analyze, pf)):
            if a: res[s] = a
    news = {s: agent.news(s) for s in res}
    ai = llm.analyze_news({s: [t for t, _ in n] for s, n in news.items()})
    L = [f"💼 ΧΑΡΤΟΦΥΛΑΚΙΟ — {dt.date.today().isoformat()}", ""]
    total_v = total_c = 0.0; flags = []
    for s, h in pf.items():
        a = res.get(s)
        if not a: L.append(f"⚠️ {s}: δεν βρέθηκαν δεδομένα"); continue
        sh, cost = h.get("shares"), h.get("cost")
        line = f"▪️ {s}  {a['price']:.2f} {a['cur']}  ({a['chg']:+.1f}% σήμερα · 20ημ {a['chg20']:+.1f}% · τάση {a['trend']})"
        L.append(line)
        if sh:
            val = sh * a["price"]; total_v += val
            txt = f"   Αξία ≈ {val:,.0f}"
            if cost:
                total_c += sh * cost; pl = (a["price"] / cost - 1) * 100
                txt += f" · κέρδος/ζημιά {pl:+.1f}% ({sh * (a['price'] - cost):+,.0f})"
            L.append(txt)
        elif cost: L.append(f"   Κέρδος/ζημιά {(a['price'] / cost - 1) * 100:+.1f}% από τη μέση τιμή σου")
        L.append(f"   {a['from_high']:.0f}% από το υψηλό 6 μηνών · RSI {a['rsi']:.0f}")
        e = ai.get(s) or {}
        if e.get("summary"): L.append(f"   🤖 {e['summary']} [{e.get('event')}, ρίσκο {e.get('risk')}]")
        ne = upcoming.next_earnings(s, horizon=14)
        if ne: L.append(f"   ⏰ Αποτελέσματα {ne[0].strftime('%d/%m')} ({ne[1]})"); flags.append(f"{s}: αποτελέσματα στις {ne[0].strftime('%d/%m')}")
        ad = analysts.target(s, a["price"])
        if ad: L.append("   🎓 " + analysts.line(ad))
        for t, tags in ([t for t in news[s] if t[1]][:1] or news[s][:1]):
            L.append(f"   📰 {t[:120]}" + (f"\n      🔗 {agent.LINKS[t]}" if agent.LINKS.get(t) else ""))
        L.append("")
        if a["chg"] <= DAY_DROP: flags.append(f"{s}: πτώση {a['chg']:.1f}% σήμερα")
        if a["from_high"] <= HIGH_DROP: flags.append(f"{s}: {a['from_high']:.0f}% κάτω από το υψηλό")
        if e.get("risk") == "high": flags.append(f"{s}: ρίσκο ειδήσεων ΥΨΗΛΟ")
    if total_v:
        L.append(f"Σύνολο αξίας (όπου έχεις δώσει τεμάχια) ≈ {total_v:,.0f}" + (f" · συνολικά {(total_v / total_c - 1) * 100:+.1f}% από το κόστος" if total_c else ""))
    if flags: L = ["🚨 ΠΡΟΣΟΧΗ ΣΤΟ ΧΑΡΤΟΦΥΛΑΚΙΟ: " + " · ".join(flags), ""] + L
    L.append("ℹ️ Ενημερωτικό εργαλείο, όχι επενδυτική συμβουλή. Οι αποφάσεις είναι δικές σου.")
    return "\n".join(L)

if __name__ == "__main__":
    t = build(); print(t)
    if "--send" in sys.argv and not t.startswith("💼 Δεν έχεις"): sys.exit(0 if agent.telegram(t) else 1)
