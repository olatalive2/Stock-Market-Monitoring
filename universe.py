#!/usr/bin/env python3
"""US stock universe from free public lists: S&P 500 (large), S&P 400 (mid), S&P 600 (small caps), from Wikipedia constituent tables.
Cached in data/universe.json (refreshed monthly) so a Wikipedia outage never stops the scanners."""
import os, re, json, html, datetime as dt
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "data", "universe.json")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
PAGES = {"large": "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
         "mid": "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies",
         "small": "https://en.wikipedia.org/wiki/List_of_S%26P_600_companies"}

def parse_table(page_html):
    """[(ticker, name, sector)] from the first wikitable (the 'constituents' table). Yahoo uses '-' for class shares (BRK.B -> BRK-B)."""
    i = page_html.find('id="constituents"')
    seg = page_html[i if i >= 0 else 0:]
    rows = []
    for tr in seg.split("<tr")[2:]:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 3: continue
        txt = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in tds]
        t = txt[0].replace(".", "-")
        if re.fullmatch(r"[A-Z][A-Z0-9\-]{0,6}", t): rows.append((t, txt[1], txt[2]))
        if "</table>" in tr: break
    return rows

def fetch():
    out = {}
    for tier, url in PAGES.items():
        r = requests.get(url, headers=UA, timeout=40); r.raise_for_status()
        for t, name, sector in parse_table(r.text):
            out.setdefault(t, dict(tier=tier, name=name, sector=sector))
    return out

def load(refresh_days=30):
    try:
        d = json.load(open(PATH, encoding="utf-8"))
        if (dt.date.today() - dt.date.fromisoformat(d["updated"])).days < refresh_days and d["symbols"]: return d["symbols"]
    except Exception: d = None
    try:
        sy = fetch()
        if len(sy) > 900:                                  # sanity check: expect ~1500
            os.makedirs(os.path.dirname(PATH), exist_ok=True)
            json.dump({"updated": dt.date.today().isoformat(), "symbols": sy}, open(PATH, "w", encoding="utf-8"), ensure_ascii=False)
            return sy
    except Exception as e: print(f"[universe] refresh failed: {type(e).__name__}")
    return d["symbols"] if d else {}

if __name__ == "__main__":
    u = load(refresh_days=0)
    from collections import Counter
    print(len(u), Counter(v["tier"] for v in u.values())); print(list(u.items())[:3]); print(Counter(v["sector"] for v in u.values()).most_common(4))
