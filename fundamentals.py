#!/usr/bin/env python3
"""Fundamentals from SEC XBRL 'companyfacts' (free, official, annual 10-K data, US companies only).
Gives revenue growth, margins, cash flow, debt, P/E. Annual data can be up to a year old: it is context, not a timing tool."""
import json, os, sys, time, datetime as dt
import agent

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "fund_cache.json")
TTL_DAYS = 7

CONCEPTS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "op_cash": ["NetCashProvidedByUsedInOperatingActivities"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasic"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "debt": ["LongTermDebt", "LongTermDebtNoncurrent", "DebtLongtermAndShorttermCombinedAmount"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
}

def annual_series(facts, names, unit="USD"):
    """{period_end: value} from 10-K facts. Merges ALL concept names (companies switch tags over the years);
    earlier names in the list win for the same period end. Flow items must span ~1 year; balance-sheet items have no start."""
    out = {}
    for n in reversed(names):                       # lowest priority first, higher priority overwrites
        best = {}
        for e in facts.get("us-gaap", {}).get(n, {}).get("units", {}).get(unit, []):
            if e.get("form") != "10-K": continue
            if "start" in e:
                days = (dt.date.fromisoformat(e["end"]) - dt.date.fromisoformat(e["start"])).days
                if not 340 <= days <= 380: continue
            cur = best.get(e["end"])
            if not cur or e["filed"] > cur["filed"]: best[e["end"]] = e
        out.update({end: e["val"] for end, e in best.items()})
    return dict(sorted(out.items()))

def last2(series):
    ks = sorted(series)
    return (series[ks[-1]], series[ks[-2]], ks[-1]) if len(ks) >= 2 else ((series[ks[-1]], None, ks[-1]) if ks else (None, None, None))

def compute(facts, price=None):
    f = {}
    for key, names in CONCEPTS.items():
        unit = "USD/shares" if key == "eps" else "USD"
        f[key] = annual_series(facts, names, unit)
    rev, rev0, end = last2(f["revenue"]); ni, ni0, _ = last2(f["net_income"])
    ocf, _, _ = last2(f["op_cash"]); eps, eps0, _ = last2(f["eps"]); eq, _, _ = last2(f["equity"])
    debt, _, _ = last2(f["debt"]); cash, _, _ = last2(f["cash"])
    out = {"fy_end": end}
    if rev and rev0: out["rev_growth"] = (rev / rev0 - 1) * 100
    if rev and ni is not None: out["net_margin"] = ni / rev * 100
    if ocf is not None and ni: out["cash_conv"] = ocf / ni if ni > 0 else None
    if debt is not None and eq and eq > 0: out["debt_equity"] = debt / eq
    if debt is not None and cash is not None: out["net_debt"] = debt - cash
    if eps is not None: out["eps"] = eps
    if eps0 and eps is not None and eps0 > 0: out["eps_growth"] = (eps / eps0 - 1) * 100
    if price and eps and eps > 0: out["pe"] = price / eps
    out["profitable"] = (ni or 0) > 0
    if "rev_growth" not in out and "net_margin" not in out and eps is None: return None   # no usable data (e.g. different tagging)
    return out

def notes(m):
    """Greek one-line summary + flags from computed metrics (tolerates missing/None values)."""
    g = lambda k: m.get(k)
    n = []
    if g("rev_growth") is not None: n.append(f"έσοδα {g('rev_growth'):+.0f}% ετησίως")
    if g("net_margin") is not None: n.append(f"καθαρό περιθώριο {g('net_margin'):.0f}%")
    if g("pe") is not None: n.append(f"P/E {g('pe'):.0f}")
    if g("debt_equity") is not None: n.append(f"χρέος/ίδια κεφάλαια {g('debt_equity'):.1f}")
    flags = []
    if not m.get("profitable"): flags.append("ζημιογόνα")
    if (g("rev_growth") or 0) < -5: flags.append("πτώση εσόδων")
    if (g("debt_equity") or 0) > 3: flags.append("υψηλό χρέος")
    if (g("pe") or 0) > 60: flags.append("ακριβή αποτίμηση")
    if g("cash_conv") is not None and g("cash_conv") < 0.6: flags.append("αδύναμη ταμειακή μετατροπή")
    return ", ".join(n), flags

def quality_points(m):
    """-12..+12 adjustment to the attention score (fundamental backdrop)."""
    p = 0
    if m.get("profitable"): p += 3
    else: p -= 5
    g = m.get("rev_growth")
    if g is not None: p += 4 if g > 10 else (1 if g > 0 else -4)
    if (m.get("debt_equity") or 0) > 3: p -= 3
    pe = m.get("pe")
    if pe is not None: p += 2 if pe < 25 else (-2 if pe > 60 else 0)
    return max(-12, min(12, p))

def get_metrics(sym, price=None):
    cik = agent.cik_map().get(sym)
    if not cik: return None
    try: cache = json.load(open(CACHE))
    except Exception: cache = {}
    today = dt.date.today()
    c = cache.get(sym)
    if c and (today - dt.date.fromisoformat(c["date"])).days < TTL_DAYS and "m" in c:
        m = dict(c["m"]) if c["m"] else None          # a cached "no usable data" result is stored as None
    else:
        r = agent.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", headers=agent.SEC_UA)
        if not r: return None
        try: m = compute(r.json()["facts"], None)
        except Exception: return None
        cache[sym] = {"date": today.isoformat(), "m": m}
        json.dump(cache, open(CACHE, "w")); time.sleep(0.15)
    if m is None: return None
    if price and m.get("eps") and m["eps"] > 0: m["pe"] = price / m["eps"]
    return m

if __name__ == "__main__":
    for s in sys.argv[1:] or ["AAPL", "MSFT", "NVDA", "INTC", "PLTR", "TSLA"]:
        m = get_metrics(s); print(s, notes(m) if m else "n/a", m and m.get("fy_end"))
