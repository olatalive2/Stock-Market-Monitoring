"""User-managed data (edited from Telegram commands): extra watchlist tickers + portfolio holdings. Stored in data/ (never overwritten by the code sync)."""
import os, re, json

HERE = os.path.dirname(os.path.abspath(__file__))
WL = os.path.join(HERE, "data", "user_watchlist.json")
PF = os.path.join(HERE, "data", "portfolio.json")
LV = os.path.join(HERE, "data", "levels.json")
TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")

def _load(p, default):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return default

def _save(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)

def valid(sym): return bool(TICKER.match(sym or ""))

def watchlist(): return [s for s in _load(WL, []) if valid(s)]
def add_watch(sym):
    w = watchlist()
    if sym in w: return False
    _save(WL, sorted(w + [sym])); return True
def remove_watch(sym):
    w = watchlist()
    if sym not in w: return False
    _save(WL, [s for s in w if s != sym]); return True

def portfolio(): return {s: v for s, v in _load(PF, {}).items() if valid(s)}
def hold(sym, shares=None, cost=None):
    p = portfolio(); p[sym] = {k: v for k, v in (("shares", shares), ("cost", cost)) if v is not None}; _save(PF, p)
def unhold(sym):
    p = portfolio()
    if sym not in p: return False
    del p[sym]; _save(PF, p); return True

def levels(): return {s: v for s, v in _load(LV, {}).items() if valid(s)}
def set_level(sym, kind, price):
    """kind: 'target' | 'stop'."""
    lv = levels(); lv.setdefault(sym, {})[kind] = price; _save(LV, lv)
def clear_levels(sym):
    lv = levels()
    if sym not in lv: return False
    del lv[sym]; _save(LV, lv); return True

def extra_symbols():
    """Everything the user added: watchlist + holdings + symbols with a target/stop (deduped, order kept)."""
    return list(dict.fromkeys(watchlist() + list(portfolio()) + list(levels())))
