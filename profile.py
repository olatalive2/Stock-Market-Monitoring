#!/usr/bin/env python3
"""Company profile from the history DB: python profile.py NVDA  (build the DB first: python history.py NVDA)"""
import sys, datetime as dt
import history, fundamentals, upcoming, agent

def b(x): return "n/a" if x is None else f"{x/1e9:,.1f}B"
def p(x): return "n/a" if x is None else f"{x:+.0f}%"

def show(sym):
    d = history.load(sym)
    if not d: print(f"Δεν υπάρχει βάση για {sym}. Τρέξε: python history.py {sym}"); return
    print(f"═══ {sym} — {d['name']} (ενημερώθηκε {d['updated']}) ═══\n")
    print("ΕΤΗΣΙΑ ΑΠΟΤΕΛΕΣΜΑΤΑ (δισ. USD)")
    for a in d["annual"]:
        m = (a["net_income"] / a["revenue"] * 100) if a.get("net_income") is not None and a.get("revenue") else None
        print(f"   {a['fy_end']}  έσοδα {b(a['revenue']):>9}  καθαρά κέρδη {b(a['net_income']):>9}  περιθώριο {('%.0f%%' % m) if m is not None else 'n/a':>5}  EPS {a['eps'] if a['eps'] is not None else 'n/a'}")
    print("\nΤΕΛΕΥΤΑΙΑ ΤΡΙΜΗΝΑ")
    for q in d["quarterly"][-8:]:
        print(f"   {q['end']}  έσοδα {b(q['revenue']):>9}  καθαρά κέρδη {b(q.get('net_income')):>9}")
    pr = d.get("price")
    if pr:
        print(f"\nΤΙΜΗ {pr['last']} ({pr['as_of']}): 1έτος {p(pr['ret_1y'])} · 2έτη {p(pr['ret_2y'])} · 3έτη {p(pr['ret_3y'])} · 4έτη {p(pr['ret_4y'])} · "
              f"μέγιστη πτώση 5ετίας {pr['max_drawdown_5y']}% · υψηλό {pr['high_5y']} · χαμηλό {pr['low_5y']}")
    if d.get("earnings_reactions"):
        print("\nΑΝΤΙΔΡΑΣΗ ΜΕΤΟΧΗΣ ΣΤΑ ΑΠΟΤΕΛΕΣΜΑΤΑ (κλείσιμο πριν → κλείσιμο μετά)")
        print("   " + " · ".join(f"{r['date']} {r['move_pct']:+.1f}%" for r in d["earnings_reactions"][:8]))
    if d.get("outlook"):
        o = d["outlook"]; print(f"\nΤΙ ΛΕΕΙ Η ΔΙΟΙΚΗΣΗ για το μέλλον (από ανακοίνωση {o['release_date']}, αυτόματη περίληψη AI — έλεγξε στην πηγή)")
        for s in o["summary"]: print(f"   • {s}")
        for u in o.get("sources", []): print(f"   🔗 {u}")
    m = fundamentals.get_metrics(sym, (pr or {}).get("last"))
    if m:
        n, fl = fundamentals.notes(m); print(f"\nΣΗΜΕΡΑ: {n}" + (f"  ⚠️ {', '.join(fl)}" if fl else ""))
    nxt = [x for x in upcoming.earnings([sym], dt.date.today(), dt.date.today() + dt.timedelta(days=45))]
    if nxt: print("ΕΠΟΜΕΝΑ ΑΠΟΤΕΛΕΣΜΑΤΑ: " + ", ".join(f"{d} ({w}, EPS {e})" for d, s, w, e, q in nxt))

if __name__ == "__main__":
    import io, contextlib
    send = "--send" in sys.argv
    for s in [a for a in sys.argv[1:] if not a.startswith("--")] or ["NVDA"]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            d = history.profile_doc(s.upper())          # curated DB if present, else built on the fly
            if d and not history.load(s.upper()): history.save(d)
            show(s.upper())
        out = buf.getvalue(); print(out)
        if send and out.strip(): agent.telegram(out)
