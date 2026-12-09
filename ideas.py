"""'Ιδέες για μελέτη': shortlist of stocks that pass a strict, explainable checklist. NOT buy/sell advice.
Pure selection logic (no network except the optional earnings lookup passed in). Every idea lists WHY it passed and WHAT could go wrong."""
import fundamentals

MIN_SCORE = 62
BAD_FUND = ("ζημιογόνα", "υψηλό χρέος", "πτώση εσόδων")

def checks(a):
    """Return (passes, reasons_for, risks, kind). kind = 'trend' | 'dip' | None."""
    L = a.get("llm") or {}
    fn, ff = fundamentals.notes(a["fund"]) if a.get("fund") else ("", [])
    if not a.get("fund"): return False, [], [], None                      # no fundamentals -> no idea (avoid blind picks)
    if any(f in BAD_FUND for f in ff): return False, [], [], None
    if L.get("risk") == "high" or L.get("sentiment", 0) < 0: return False, [], [], None
    if a["rsi"] >= 75 or a["chg"] >= 8: return False, [], [], None        # don't chase spikes
    pro, risks, kind = [], [], None
    if a["score"] >= MIN_SCORE and a["trend"] != "↓":
        kind = "trend"; pro.append(f"score {a['score']}/100, τάση {a['trend']}, 20ημ {a['chg20']:+.0f}%")
    elif a["rsi"] <= 35 and a["trend"] != "↓" and a["fund_pts"] > 0 and a["score"] >= 48:
        kind = "dip"; pro.append(f"πτώση σε υπερπουλημένο επίπεδο (RSI {a['rsi']:.0f}) με υγιή θεμελιώδη")
    if not kind: return False, [], [], None
    if fn: pro.append(fn)
    if L.get("summary"): pro.append("ειδήσεις: " + L["summary"])
    if "ακριβή αποτίμηση" in ff: risks.append("ακριβή αποτίμηση (υψηλό P/E)")
    if "αδύναμη ταμειακή μετατροπή" in ff: risks.append("αδύναμη ταμειακή μετατροπή")
    if a["trend"] == "→": risks.append("τάση ουδέτερη")
    if L.get("risk") == "medium": risks.append("ρίσκο ειδήσεων μέτριο")
    if a["rsi"] >= 65: risks.append(f"RSI {a['rsi']:.0f} (πλησιάζει υπεραγορασμένο)")
    return True, pro, risks, kind

def pick(results, earnings_lookup=None, limit=3, today=None, analyst=None, insider=None):
    """results: analysed stocks (with score/fund/llm). earnings_lookup(sym)->(date, when)|None. Returns list of dicts."""
    out = []
    for a in results:
        if a["sym"] in ("SPY", "QQQ") or a.get("market") != "US": continue
        ok, pro, risks, kind = checks(a)
        if not ok: continue
        conf = 3 + (a["rsi"] < 65)                                          # confidence = how many of 6 independent checks are clean
        ne = earnings_lookup(a["sym"]) if earnings_lookup else None
        near_e = False
        if ne:
            days = (ne[0] - today).days if today else None
            if days is not None and days <= 3: continue                    # results imminent -> too uncertain
            if days is not None and days <= 10: risks.append(f"αποτελέσματα σε {days} μέρες ({ne[0].strftime('%d/%m')})"); near_e = True
        conf += not near_e
        if analyst:                                                         # Wall Street consensus (free Nasdaq data)
            import analysts
            d = analyst(a["sym"], a["price"])
            if d:
                pro.append(analysts.line(d))
                bad = d.get("upside", 0) < 0 or d["sell"] > d["buy"]
                conf += not bad
                if d.get("upside", 0) < 0: risks.append("η τιμή είναι πάνω από τη μέση τιμή-στόχο των αναλυτών")
                if d["sell"] > d["buy"]: risks.append("περισσότεροι αναλυτές με «πώληση» από «αγορά»")
        else: conf += 1
        if insider:                                                         # open-market insider buys (last 30 days)
            import insiders
            ib = insider(a["sym"])
            if ib: pro.append(insiders.line(ib))
        out.append(dict(sym=a["sym"], price=a["price"], cur=a["cur"], score=a["score"], kind=kind, pro=pro, risks=risks, rsi=a["rsi"], conf=conf, conf_total=6))
    out.sort(key=lambda d: (-d["score"] if d["kind"] == "trend" else -d["score"] + 5) - (6 if any("insiders" in p for p in d["pro"]) else 0))
    return out[:limit]

def format_ideas(ideas):
    L = ["💡 ΙΔΕΕΣ ΓΙΑ ΜΕΛΕΤΗ (όχι εντολές αγοράς)"]
    if not ideas:
        L.append("   Σήμερα καμία μετοχή δεν περνά όλα τα φίλτρα (score, τάση, θεμελιώδη, ειδήσεις, χωρίς πρόσφατη υπερβολική άνοδο). Το «τίποτα» είναι κι αυτό απάντηση.")
    for d in ideas:
        tag = "τάση" if d["kind"] == "trend" else "πτώση σε υγιή εταιρεία"
        L.append(f"   ▶ {d['sym']}  {d['price']:.2f} {d['cur']}  · {tag}")
        for p in d["pro"][:5]: L.append(f"      ✔ {p}")
        for r in d["risks"][:3]: L.append(f"      ⚠ {r}")
    L.append("   ℹ️ Πέρασαν ένα αυστηρό checklist, ΔΕΝ είναι πρόβλεψη. Το ιστορικό backtest έδειξε μικρό/αβέβαιο πλεονέκτημα. Κάνε δική σου έρευνα (workflow «Profile» για το πλήρες ιστορικό της εταιρείας) και μην βάλεις περισσότερα απ' όσα αντέχεις να χάσεις. Η απόδοση αυτών των ιδεών καταγράφεται στο ημερολόγιο ακρίβειας.")
    return L + [""]
