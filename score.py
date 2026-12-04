"""Attention score 0-100 per stock. Pure function, no network. NOT a buy/sell signal."""

KW_GOOD, KW_BAD = 4, -5

def news_points(a, llm=None):
    """Return (points, note). LLM sentiment (-2..2) overrides keyword guess when available."""
    if llm:
        pts = max(-2, min(2, int(llm.get("sentiment", 0)))) * 8
        if llm.get("risk") == "high": pts -= 5
        return pts, "LLM"
    pts = 0
    for _, tags in a.get("news", []):
        if "good" in tags: pts += KW_GOOD
        if "bad" in tags: pts += KW_BAD
    return max(-16, min(16, pts)), "keywords"

def score(a, llm=None):
    s, why = 50.0, []
    if a["trend"] == "↑": s += 12; why.append("τάση ανοδική")
    elif a["trend"] == "↓": s -= 12; why.append("τάση πτωτική")
    m = max(-10.0, min(10.0, a["chg20"]))          # 20-day momentum, capped
    s += m
    if a["rsi"] <= 30: s += 8; why.append(f"υπερπουλημένο RSI {a['rsi']:.0f} (πιθανή αντίδραση)")
    elif a["rsi"] >= 70: s -= 8; why.append(f"υπεραγορασμένο RSI {a['rsi']:.0f}")
    if a["vx"] >= 2 and a["chg"] > 0: s += 5; why.append("άνοδος με αυξημένο όγκο")
    if a["vx"] >= 2 and a["chg"] < 0: s -= 5; why.append("πτώση με αυξημένο όγκο")
    np_, src = news_points(a, llm)
    s += np_
    if np_: why.append(f"ειδήσεις {np_:+d} ({src})")
    fp = a.get("fund_pts", 0)
    if fp: s += fp; why.append(f"θεμελιώδη {fp:+d}")
    if any(f[0] in ("SC 13D", "SC 13D/A", "SC TO-T", "DEFM14A", "S-4") for f in a.get("filings", [])):
        s += 8; why.append("SEC: πιθανή εξαγορά/μεγάλος αγοραστής")
    return max(0, min(100, round(s))), why

def label(sc):
    if sc >= 70: return "🟢 ισχυρή εικόνα"
    if sc >= 58: return "🟡 θετική"
    if sc > 42: return "⚪ ουδέτερη"
    if sc > 30: return "🟠 αδύναμη"
    return "🔴 αρνητική"
