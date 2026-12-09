#!/usr/bin/env python3
"""Accuracy journal: logs every alert the agent sends, later measures what the stock actually did (vs SPY) and reports
which alert types were informative. Free data only (Yahoo daily closes).
Entry = close of the first trading day AFTER the alert date (conservative, same as backtest.py).
  r0  = immediate reaction: entry close vs close on alert day, minus SPY
  r5 / r20 = return 5 / 20 trading days after entry, minus SPY.
Usage: python journal.py update [--send-on-friday] | python journal.py report [--send]"""
import os, sys, json, bisect, datetime as dt, statistics as st
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "data", "journal.json")
HZ = (5, 20)
MIN_N = 20

def load():
    try: return json.load(open(PATH, encoding="utf-8"))
    except Exception: return []

def save(rows):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    json.dump(rows, open(PATH, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

def log(kind, sym, detail="", day=None):
    """Append one alert (deduped per day/symbol/kind). Never raises: journaling must not break alerting."""
    try:
        day = day or dt.datetime.now(dt.timezone.utc).date().isoformat()
        rows = load()
        if any(r["d"] == day and r["s"] == sym and r["k"] == kind for r in rows): return
        rows.append({"d": day, "s": sym, "k": kind, "x": detail[:120]}); save(rows)
    except Exception as ex: print(f"[journal] {type(ex).__name__}")

def log_many(items):
    """items: [(kind, sym, detail)] — one read/write for the whole batch."""
    try:
        day = dt.datetime.now(dt.timezone.utc).date().isoformat(); rows = load()
        have = {(r["d"], r["s"], r["k"]) for r in rows}
        for kind, sym, detail in items:
            if (day, sym, kind) not in have: rows.append({"d": day, "s": sym, "k": kind, "x": detail[:120]}); have.add((day, sym, kind))
        save(rows)
    except Exception as ex: print(f"[journal] {type(ex).__name__}")

def _hist(sym):
    import backtest
    return backtest.history_with_dates(sym, "1y")

def measure(entry, h, spy):
    """Fill outcomes available so far. h/spy = (closes, volumes, dates). Returns True if anything changed."""
    c, _, ds = h; sc_, _, sds = spy
    d0 = dt.date.fromisoformat(entry["d"])
    i = bisect.bisect_right(ds, d0)                  # first trading day strictly after the alert day = entry
    j = bisect.bisect_right(sds, d0)
    if i >= len(ds) or i < 1 or j >= len(sds): return False
    out = entry.setdefault("o", {}); changed = False
    def sret(a, b):                                   # SPY return between two stock dates
        ia, ib = bisect.bisect_right(sds, ds[a]) - 1, bisect.bisect_right(sds, ds[b]) - 1
        return (sc_[ib] / sc_[ia] - 1) * 100
    if "r0" not in out:
        out["r0"] = round((c[i] / c[i-1] - 1) * 100 - sret(i-1, i), 2); changed = True
    for k in HZ:
        key = f"r{k}"
        if key not in out and i + k < len(ds):
            out[key] = round((c[i+k] / c[i] - 1) * 100 - sret(i, i+k), 2); changed = True
    return changed

def update():
    rows = load(); today = dt.date.today()
    pend = [r for r in rows if "r20" not in r.get("o", {}) and (today - dt.date.fromisoformat(r["d"])).days <= 60]
    syms = sorted({r["s"] for r in pend})
    if not syms: print("[journal] τίποτα προς ενημέρωση"); return 0
    spy = _hist("SPY")
    if not spy: print("[journal] δεν βρέθηκε SPY"); return 0
    with ThreadPoolExecutor(max_workers=6) as ex: hs = dict(zip(syms, ex.map(_hist, syms)))
    n = sum(1 for r in pend if hs.get(r["s"]) and measure(r, hs[r["s"]], spy))
    save(rows); print(f"[journal] ενημερώθηκαν {n} από {len(pend)} εγγραφές"); return n

def stats(rows):
    g = {}
    for r in rows:
        o = r.get("o", {})
        a = g.setdefault(r["k"], {"n": 0, "r0": [], "r5": [], "r20": []}); a["n"] += 1
        for k in ("r0", "r5", "r20"):
            if k in o: a[k].append(o[k])
    return g

def m(x): return f"{st.mean(x):+.1f}%" if x else "—"
def beat(x): return f"{sum(v > 0 for v in x) / len(x) * 100:.0f}%" if x else "—"

def report(days=None, title="Ημερολόγιο ακρίβειας"):
    rows = load()
    if days: rows = [r for r in rows if (dt.date.today() - dt.date.fromisoformat(r["d"])).days <= days]
    if not rows: return "📒 Ημερολόγιο ακρίβειας: δεν έχει καταγραφεί ακόμα καμία ειδοποίηση."
    g = stats(rows); done = sum(1 for r in rows if "r5" in r.get("o", {}))
    L = [f"📒 {title} — {dt.date.today().isoformat()}",
         f"Καταγεγραμμένες ειδοποιήσεις: {len(rows)} · με αποτέλεσμα 5 ημερών: {done}", "",
         "Τι έκανε η μετοχή ΜΕΤΑ από κάθε τύπο ειδοποίησης, σε σχέση με το S&P 500 (SPY):",
         "(r0 = άμεση αντίδραση επόμενης μέρας · r5/r20 = μετά 5/20 εργάσιμες · «πάνω από SPY» = ποσοστό που ξεπέρασε την αγορά)", ""]
    ordered = sorted(g.items(), key=lambda kv: -kv[1]["n"])
    for k, a in ordered:
        warn = "" if len(a["r5"]) >= MIN_N else "  ⚠️ λίγα δείγματα"
        L.append(f"• {k}  (n={a['n']})\n   άμεση {m(a['r0'])} · 5ημ {m(a['r5'])} (πάνω από SPY {beat(a['r5'])}) · 20ημ {m(a['r20'])} (πάνω από SPY {beat(a['r20'])}){warn}")
    ideas_ = [r for r in rows if r["k"].startswith("idea") and "r5" in r.get("o", {})]
    if ideas_:
        r5 = [r["o"]["r5"] for r in ideas_]; r20 = [r["o"]["r20"] for r in ideas_ if "r20" in r["o"]]
        L += ["", f"💡 ΙΔΕΕΣ ΓΙΑ ΜΕΛΕΤΗ ({len(ideas_)} με αποτέλεσμα): μέση υπεραπόδοση έναντι S&P 5ημ {m(r5)} (πάνω από SPY {beat(r5)})" + (f" · 20ημ {m(r20)} (πάνω από SPY {beat(r20)})" if r20 else "") +
              ("" if len(ideas_) >= MIN_N else "  ⚠️ λίγα δείγματα")]
        verdict = "Δεν υπάρχουν ακόμα αρκετά δεδομένα για συμπέρασμα." if len(ideas_) < MIN_N else ("Οι ιδέες ξεπερνούν μέχρι τώρα την αγορά, αλλά αυτό δεν εγγυάται το μέλλον." if st.mean(r5) > 0 and sum(v > 0 for v in r5) / len(r5) > .5 else "Οι ιδέες ΔΕΝ ξεπερνούν την αγορά μέχρι τώρα — μην τις εμπιστεύεσαι τυφλά.")
        L.append("   Συμπέρασμα: " + verdict)
    big = sorted([(r["o"]["r5"], r) for r in rows if "r5" in r.get("o", {})], key=lambda t: -abs(t[0]))[:5]
    if big:
        L += ["", "Οι μεγαλύτερες κινήσεις 5 ημερών μετά από ειδοποίηση:"] + [f"   {v:+.1f}%  {r['s']} · {r['k']} ({r['d']})" for v, r in big]
    L += ["", "ℹ️ Λίγα δείγματα = μην βγάζεις συμπεράσματα. Όσο μαζεύονται ειδοποιήσεις, τόσο πιο αξιόπιστα νούμερα. Όχι επενδυτική συμβουλή."]
    return "\n".join(L)

def idea_line(days=60):
    """One line for the weekly: how the 'ideas' did vs the S&P so far ('' when there is nothing measured yet)."""
    rows = [r for r in load() if r["k"].startswith("idea") and "r5" in r.get("o", {}) and (dt.date.today() - dt.date.fromisoformat(r["d"])).days <= days]
    if not rows: return ""
    r5 = [r["o"]["r5"] for r in rows]
    return f"💡 Ιδέες ({len(rows)} με αποτέλεσμα): μέση υπεραπόδοση vs S&P στις 5 ημέρες {m(r5)}, πάνω από SPY {beat(r5)}" + ("  ⚠️ λίγα δείγματα" if len(rows) < MIN_N else "")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "update": update()
    if "--monthly" in sys.argv or ("--send-monthly-first-friday" in sys.argv and dt.date.today().weekday() == 4 and dt.date.today().day <= 7):
        t = report(days=35, title="Μηνιαία αναφορά ακρίβειας (τελευταίες ~5 εβδομάδες)"); print(t)
        if "--send-monthly-first-friday" in sys.argv or "--send" in sys.argv:
            import agent; agent.telegram(t)
    send = "--send" in sys.argv or ("--send-on-friday" in sys.argv and dt.date.today().weekday() == 4)
    if cmd == "report" or send:
        t = report(); print(t)
        if send:
            import agent; agent.telegram(t)
