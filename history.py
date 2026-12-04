#!/usr/bin/env python3
"""Company history database (free sources): 5y annual + ~12 quarters of results from SEC XBRL, 4y price performance,
and how the stock reacted to each of its last earnings releases. Stored as data/companies/<SYMBOL>.json (committed to the repo).
Optionally adds management's outlook/targets summarised by Gemini from the latest earnings release (llm.summarize_outlook)."""
import os, sys, json, re, html, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import agent, fundamentals, backtest, scan, llm

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "companies")
FIELDS = {"revenue": ("revenue", "USD"), "net_income": ("net_income", "USD"), "eps": ("eps", "USD/shares"),
          "op_cash": ("op_cash", "USD"), "equity": ("equity", "USD"), "debt": ("debt", "USD"), "cash": ("cash", "USD")}

def series(facts, key, unit, kind):
    """kind='annual' (340-380 day spans, or point-in-time for balance sheet) or 'quarter' (80-100 day spans). {end: value}"""
    out = {}
    for n in reversed(fundamentals.CONCEPTS[key]):
        best = {}
        for e in facts.get("us-gaap", {}).get(n, {}).get("units", {}).get(unit, []):
            if "start" in e:
                days = (dt.date.fromisoformat(e["end"]) - dt.date.fromisoformat(e["start"])).days
                ok = (340 <= days <= 380) if kind == "annual" else (80 <= days <= 100)
                if not ok: continue
            elif kind != "annual": continue
            cur = best.get(e["end"])
            if not cur or e["filed"] > cur["filed"]: best[e["end"]] = e
        out.update({end: e["val"] for end, e in best.items()})
    return dict(sorted(out.items()))

def with_q4(quarters, annual):
    """Derive Q4 = fiscal year - sum of the three quarters ending inside that year (flow items only)."""
    out = dict(quarters)
    for end, a in annual.items():
        e = dt.date.fromisoformat(end)
        inside = [v for qe, v in quarters.items() if e - dt.timedelta(days=330) < dt.date.fromisoformat(qe) < e - dt.timedelta(days=30)]
        if end not in out and len(inside) == 3: out[end] = a - sum(inside)
    return dict(sorted(out.items()))

def price_block(c, dates):
    last = c[-1]; n = len(c)
    ret = lambda days: (last / c[-1 - days] - 1) * 100 if n > days else None
    peak = c[0]; mdd = 0
    for x in c:
        peak = max(peak, x); mdd = min(mdd, (x / peak - 1) * 100)
    return dict(last=round(last, 2), as_of=str(dates[-1]), ret_1y=ret(252), ret_2y=ret(504), ret_3y=ret(756), ret_4y=ret(1008),
                max_drawdown_5y=round(mdd, 1), high_5y=round(max(c), 2), low_5y=round(min(c), 2))

def earnings_reactions(rec, c, dates, limit=12):
    """Move from the close before the 2.02 filing to the close after the first trading day following it (covers pre-market and after-hours)."""
    out = []
    for form, date, items in zip(rec["form"], rec["filingDate"], rec["items"]):
        if form != "8-K" or "2.02" not in items.split(","): continue
        d = dt.date.fromisoformat(date)
        before = [i for i, x in enumerate(dates) if x < d]; after = [i for i, x in enumerate(dates) if x > d]
        if not before or not after: continue
        b, a = before[-1], after[0]
        out.append(dict(date=date, move_pct=round((c[a] / c[b] - 1) * 100, 1)))
        if len(out) >= limit: break
    return out

def latest_release(sym, cik, rec):
    """(date, [urls]) of the press-release (+ CFO commentary if any) of the latest 8-K with Item 2.02. Exhibit names vary a lot."""
    for form, date, items, acc, primary in zip(rec["form"], rec["filingDate"], rec["items"], rec["accessionNumber"], rec["primaryDocument"]):
        if form == "8-K" and "2.02" in items.split(","):
            base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/"
            idx = agent.get(base + "index.json", headers=agent.SEC_UA)
            if not idx: return None
            files = [(i["name"], int(i.get("size") or 0)) for i in idx.json()["directory"]["item"]
                     if i["name"].lower().endswith((".htm", ".html")) and i["name"] != primary
                     and not re.match(r"R\d+\.htm|.*index", i["name"], re.I)]
            if not files: return None
            press = [f for f in files if re.search(r"ex[-_]?99|press|release|earn|pr\.htm|_pr|pr[0-9]*\.htm", f[0], re.I)]
            comm = [f for f in files if re.search(r"commentary|outlook|cfo|presentation|slides", f[0], re.I)]
            pick = [max(press or files, key=lambda f: f[1])[0]] + ([max(comm, key=lambda f: f[1])[0]] if comm else [])
            return date, [base + n for n in dict.fromkeys(pick)]
    return None

def outlook_text(urls):
    """Headline part + the paragraphs around Outlook/Guidance/expects from each document (kept within ~13k chars)."""
    parts = []
    for u in urls:
        r = agent.get(u, headers=agent.SEC_UA)
        if not r: continue
        t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", r.text)))
        parts.append(t[:2500])
        for m in list(re.finditer(r"\b(outlook|guidance|we expect|expects?|anticipate|target)\b", t, re.I))[:3]:
            parts.append("… " + t[max(0, m.start() - 200): m.start() + 2200])
    return "\n".join(parts)[:13000]

def build_company(sym, with_outlook=True):
    cik = agent.cik_map().get(sym)
    if not cik: return None
    f = agent.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", headers=agent.SEC_UA)
    s = agent.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=agent.SEC_UA)
    h = backtest.history_with_dates(sym)
    if not (f and s): return None
    facts = f.json()["facts"]; rec = s.json()["filings"]["recent"]
    ann = {k: series(facts, k, u, "annual") for k, (_, u) in FIELDS.items()}
    qtr = {k: series(facts, k, u, "quarter") for k, (_, u) in FIELDS.items() if k in ("revenue", "net_income", "eps")}
    qtr = {k: with_q4(v, ann[k]) if k != "eps" else v for k, v in qtr.items()}
    years = sorted(ann["revenue"] or ann["net_income"])[-5:]
    annual = []
    for y in years:
        row = {"fy_end": y}
        for k in FIELDS: row[k] = ann[k].get(y)
        annual.append(row)
    qends = sorted(qtr["revenue"] or qtr["net_income"])[-12:]
    quarterly = [{"end": q, **{k: qtr[k].get(q) for k in qtr}} for q in qends]
    doc = {"symbol": sym, "name": agent.company_name(sym), "updated": dt.date.today().isoformat(), "annual": annual, "quarterly": quarterly}
    if h:
        c, v, dates = h
        doc["price"] = price_block(c, dates)
        doc["earnings_reactions"] = earnings_reactions(rec, c, dates)
    if with_outlook and os.environ.get("GEMINI_API_KEY"):
        lr = latest_release(sym, cik, rec)
        if lr:
            o = llm.summarize_outlook(sym, outlook_text(lr[1]))
            if o: doc["outlook"] = dict(sources=lr[1], release_date=lr[0], summary=o)
    return doc

def save(doc):
    os.makedirs(DB, exist_ok=True)
    json.dump(doc, open(os.path.join(DB, f"{doc['symbol']}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def load(sym):
    try: return json.load(open(os.path.join(DB, f"{sym}.json"), encoding="utf-8"))
    except Exception: return None

AUTO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "profile_cache")

def profile_doc(sym, max_age=30):
    """History doc from the curated DB, else an auto-built one (cached `max_age` days; no LLM, ~3 free requests)."""
    d = load(sym)
    if d: return d
    p = os.path.join(AUTO, f"{sym}.json")
    try:
        d = json.load(open(p, encoding="utf-8"))
        if (dt.date.today() - dt.date.fromisoformat(d["updated"])).days <= max_age: return d
    except Exception: pass
    try: d = build_company(sym, with_outlook=False)
    except Exception: d = None
    if d:
        os.makedirs(AUTO, exist_ok=True); json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return d

def cagr(a, b, years):
    return ((b / a) ** (1 / years) - 1) * 100 if a and b and a > 0 and b > 0 and years > 0 else None

def quick_profile(sym):
    """2-4 compact Greek lines: multi-year results trend, price history, earnings reactions, management outlook (if curated)."""
    d = profile_doc(sym)
    if not d: return []
    L = []; an = [x for x in d.get("annual", []) if x.get("revenue")]
    if len(an) >= 2:
        yrs = int(an[-1]["fy_end"][:4]) - int(an[0]["fy_end"][:4]); g = cagr(an[0]["revenue"], an[-1]["revenue"], yrs)
        last = an[-1]; mg = (last["net_income"] / last["revenue"] * 100) if last.get("net_income") is not None else None
        prof = ["κερδοφόρα" if (x.get("net_income") or 0) > 0 else "ζημιογόνα" for x in an]
        L.append(f"🗂️ Ιστορικό {len(an)} ετών: έσοδα {an[0]['revenue']/1e9:.1f}B→{last['revenue']/1e9:.1f}B" + (f" ({g:+.0f}%/έτος)" if g is not None else "")
                 + (f", περιθώριο κέρδους {mg:.0f}%" if mg is not None else "") + f" · {prof.count('κερδοφόρα')}/{len(an)} έτη κερδοφόρα")
    pr = d.get("price")
    if pr:
        L.append(f"   Τιμή: 1έτος {pr['ret_1y']:+.0f}%" + (f" · 3έτη {pr['ret_3y']:+.0f}%" if pr.get("ret_3y") is not None else "") + f" · μέγιστη πτώση 5ετίας {pr['max_drawdown_5y']}%")
    rs = reaction_summary(sym) if load(sym) else ""
    if not rs and d.get("earnings_reactions"):
        rs = "τελευταίες αντιδράσεις στα αποτελέσματα: " + ", ".join(f"{r['move_pct']:+.0f}%" for r in d["earnings_reactions"][:4])
    if rs: L.append("   " + rs)
    o = d.get("outlook")
    if o and o.get("summary"): L.append(f"   🎯 Διοίκηση ({o['release_date']}): " + o["summary"][0][:230])
    return L

def reaction_summary(sym, n=4):
    d = load(sym)
    if not d or not d.get("earnings_reactions"): return ""
    mv = [r["move_pct"] for r in d["earnings_reactions"][:n]]
    return f"τελευταίες {len(mv)} αντιδράσεις στα αποτελέσματα: " + ", ".join(f"{m:+.0f}%" for m in mv)

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    syms = args or [s for s, m in scan.watchlist(["US"]).items() if s not in ("SPY", "QQQ")]
    workers = 3
    if "--missing-outlook" in sys.argv:        # refill only companies whose outlook is missing (gentler pace for the LLM)
        syms = [s for s in syms if load(s) and not load(s).get("outlook")]; workers = 1
    agent.cik_map(); ok = 0
    def one(s):
        try: return s, build_company(s, with_outlook="--no-outlook" not in sys.argv)
        except Exception as e: return s, f"ERR {type(e).__name__}: {e}"
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for s, d in ex.map(one, syms):
            if isinstance(d, dict): save(d); ok += 1
            else: print("skip", s, d if d else "no data")
    print(f"Αποθηκεύτηκαν {ok}/{len(syms)} εταιρείες → data/companies/")
