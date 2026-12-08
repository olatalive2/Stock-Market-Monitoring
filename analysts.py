"""Wall Street analyst consensus (free Nasdaq API): average price target, range, buy/hold/sell counts."""
import agent

_C = {}
def target(sym, price=None):
    if sym in _C: d = _C[sym]
    else:
        d = None
        r = agent.get(f"https://api.nasdaq.com/api/analyst/{sym}/targetprice", headers=agent.UA)
        try:
            o = r.json()["data"]["consensusOverview"]
            if o and o.get("priceTarget"):
                d = dict(target=float(o["priceTarget"]), low=o.get("lowPriceTarget"), high=o.get("highPriceTarget"),
                         buy=o.get("buy") or 0, hold=o.get("hold") or 0, sell=o.get("sell") or 0)
        except Exception: d = None
        _C[sym] = d
    if d and price: d = dict(d, upside=(d["target"] / price - 1) * 100)
    return d

def line(d):
    if not d: return ""
    n = d["buy"] + d["hold"] + d["sell"]
    s = f"αναλυτές ({n}): μέση τιμή-στόχος ${d['target']:.0f}" + (f" ({d['upside']:+.0f}% από τώρα)" if "upside" in d else "")
    return s + f", {d['buy']} αγορά / {d['hold']} κράτημα / {d['sell']} πώληση"
