"""Insider open-market PURCHASES (Form 4, code P) in the last N days — a stronger signal than sales (which are often scheduled)."""
import filings

def buys(sym, days=30, min_usd=100_000):
    try: ev = filings.collect([sym], days=days, min_buy=min_usd, min_sell=10**15)
    except Exception: return []
    return [e for e in ev if e.get("kind") == "Form 4" and "ΑΓΟΡΑ" in e.get("label", "")]

def line(evs):
    if not evs: return ""
    return "insiders αγόρασαν: " + "; ".join(e["detail"] for e in evs[:2])
