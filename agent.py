#!/usr/bin/env python3
"""Stock watch agent - Phase 1. Free sources only: Yahoo chart API, SEC EDGAR, Google News RSS.
Not investment advice. Outputs a briefing; sends to Telegram if TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID are set."""
import json, os, sys, time, datetime as dt, html
from urllib.parse import quote
import requests, feedparser
import llm, score as sc, fundamentals, filings

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
UA = {"User-Agent": "Mozilla/5.0"}
SEC_UA = {"User-Agent": os.environ.get("SEC_USER_AGENT", "stock-watch-agent research-bot admin@example.com")}
T = CFG["thresholds"]
try:                                  # tickers added from Telegram (/add, /hold) join the US watchlist
    import userdata
    _us = CFG["watchlist"].setdefault("US", [])
    for _s in userdata.extra_symbols():
        if _s not in _us: _us.append(_s)
except Exception: pass

def get(url, **kw):
    for i in range(3):
        try:
            r = requests.get(url, timeout=20, **kw)
            if r.status_code == 429:
                time.sleep(2 * (i + 1)); continue
            r.raise_for_status(); return r
        except requests.RequestException:
            time.sleep(1)
    return None

def prices(sym):
    r = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(sym)}?range=6mo&interval=1d", headers=UA)
    if not r: return None
    try:
        res = r.json()["chart"]["result"][0]
        q = res["indicators"]["quote"][0]
        rows = [(c, v) for c, v in zip(q["close"], q["volume"]) if c is not None]
        if len(rows) < 30: return None
        return [c for c, _ in rows], [v or 0 for _, v in rows], res["meta"].get("currency", "")
    except Exception:
        return None

def rsi(closes, n=14):
    gains = losses = 0.0
    for a, b in zip(closes[-n-1:-1], closes[-n:]):
        d = b - a
        gains += max(d, 0); losses += max(-d, 0)
    if losses == 0: return 100.0
    rs = (gains / n) / (losses / n)
    return 100 - 100 / (1 + rs)

def analyze(sym):
    p = prices(sym)
    if not p: return None
    c, v, cur = p
    chg = (c[-1] / c[-2] - 1) * 100
    chg5 = (c[-1] / c[-6] - 1) * 100
    chg20 = (c[-1] / c[-21] - 1) * 100
    vavg = sum(v[-21:-1]) / 20 or 1
    vx = v[-1] / vavg
    ma20 = sum(c[-20:]) / 20; ma50 = sum(c[-50:]) / 50
    hi52 = max(c[-126:]); lo = min(c[-126:])
    flags = []
    if abs(chg) >= T["big_move_pct"]: flags.append(("BIG_MOVE", f"{chg:+.1f}% σήμερα"))
    if vx >= T["volume_spike_x"]: flags.append(("VOLUME", f"όγκος x{vx:.1f} του μέσου όρου"))
    r = rsi(c)
    if r >= T["rsi_overbought"]: flags.append(("OVERBOUGHT", f"RSI {r:.0f}"))
    if r <= T["rsi_oversold"]: flags.append(("OVERSOLD", f"RSI {r:.0f}"))
    if c[-1] >= hi52 * 0.995: flags.append(("NEAR_HIGH", "κοντά σε υψηλό 6μήνου"))
    if c[-1] <= lo * 1.005: flags.append(("NEAR_LOW", "κοντά σε χαμηλό 6μήνου"))
    rets_ = [(c[i] / c[i-1] - 1) * 100 for i in range(len(c) - 60, len(c) - 1)] if len(c) > 62 else []
    sd = (sum((x - sum(rets_) / len(rets_)) ** 2 for x in rets_) / len(rets_)) ** 0.5 if rets_ else 0
    z = chg / sd if sd > 0 else 0.0
    trend = "↑" if c[-1] > ma20 > ma50 else "↓" if c[-1] < ma20 < ma50 else "→"
    return dict(sym=sym, price=c[-1], cur=cur, z=z, chg=chg, chg5=chg5, chg20=chg20, vx=vx, rsi=r, trend=trend, flags=flags, from_high=(c[-1] / hi52 - 1) * 100)

_cik = None
def cik_map():
    global _cik
    if _cik is None:
        r = get("https://www.sec.gov/files/company_tickers.json", headers=SEC_UA)
        data = r.json().values() if r else []
        _cik = {v["ticker"]: str(v["cik_str"]).zfill(10) for v in data}
        _names.update({v["ticker"]: v["title"] for v in data})
    return _cik

_names = {}
def company_name(sym):
    cik_map()
    return _names.get(sym)

def sec_filings(sym, days=3):
    cik = cik_map().get(sym)
    if not cik: return []
    r = get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=SEC_UA)
    if not r: return []
    rec = r.json()["filings"]["recent"]
    cutoff = dt.date.today() - dt.timedelta(days=days)
    out = []
    for form, date, desc in zip(rec["form"], rec["filingDate"], rec.get("primaryDocDescription", [""] * len(rec["form"]))):
        if dt.date.fromisoformat(date) >= cutoff and form in CFG["sec_forms"]:
            out.append((form, date, desc))
    time.sleep(0.15)
    return out

LINKS = {}      # headline -> article url (Google News)

def news(sym):
    nm = CFG.get("search_names", {}).get(sym)
    if not nm and not sym.endswith(".AT") and company_name(sym):
        nm = f'"{company_name(sym).title()}" {sym} stock'
    name = nm or (sym + " stock")
    feed = feedparser.parse(f"https://news.google.com/rss/search?q={quote(name)}+when:2d&hl=en-US&gl=US&ceid=US:en")
    cutoff = time.time() - CFG["news_hours"] * 3600
    items = []
    for e in feed.entries[:15]:
        ts = time.mktime(e.published_parsed) if getattr(e, "published_parsed", None) else time.time()
        if ts < cutoff: continue
        title = html.unescape(e.title); low = title.lower()
        tags = [k for k, words in CFG["news_keywords"].items() if any(w.lower() in low for w in words)]
        LINKS[title] = getattr(e, "link", "")
        items.append((title, tags))
    return items

SECTORS = {"XLK": "Τεχνολογία", "XLC": "Επικοινωνίες", "XLY": "Καταναλωτικά κυκλικά", "XLP": "Καταναλωτικά βασικά", "XLF": "Χρηματοοικονομικά",
           "XLV": "Υγεία", "XLE": "Ενέργεια", "XLI": "Βιομηχανία", "XLB": "Υλικά", "XLU": "Κοινή ωφέλεια", "XLRE": "Real estate"}

def sectors_block():
    """Daily sector snapshot: which sectors lead / lag the S&P 500 (relative strength over 20 days)."""
    from concurrent.futures import ThreadPoolExecutor
    syms = ["SPY"] + list(SECTORS)
    with ThreadPoolExecutor(max_workers=6) as ex: res = dict(zip(syms, ex.map(analyze, syms)))
    spy = res.get("SPY")
    rows = [(s, res[s]) for s in SECTORS if res.get(s)]
    if not spy or len(rows) < 6: return []
    rows.sort(key=lambda r: -(r[1]["chg20"] - spy["chg20"]))
    f = lambda r: f"{SECTORS[r[0]]} {r[1]['chg']:+.1f}% σήμερα, {r[1]['chg20'] - spy['chg20']:+.1f}% vs S&P στον μήνα"
    out = ["🧭 ΚΛΑΔΟΙ (σχετική δύναμη 20 ημερών έναντι S&P 500)"]
    out += ["   ⬆ ισχυρότεροι: " + f(r) for r in rows[:3]] + ["   ⬇ πιο αδύναμοι: " + f(r) for r in rows[-3:][::-1]] + [""]
    return out

def far_from_high_block(results, limit=8, min_drop=20):
    """Watchlist names that are far below their 6-month high (possible bargains OR broken stories — check the news)."""
    far = sorted([a for a in results if a["sym"] not in ("SPY", "QQQ") and a.get("from_high", 0) <= -min_drop], key=lambda a: a["from_high"])
    if not far: return []
    out = [f"📉 ΜΑΚΡΙΑ ΑΠΟ ΤΑ ΥΨΗΛΑ (πάνω από {min_drop}% κάτω από το υψηλό 6 μηνών)"]
    for a in far[:limit]:
        L = a.get("llm") or {}
        out.append(f"   {a['sym']} {a['from_high']:.0f}% από υψηλό ({a['price']:.2f})" + (f" — {L['summary'][:110]}" if L.get("summary") else ""))
    return out + ["   (Μπορεί να είναι ευκαιρία ή να έχει χαλάσει η ιστορία της εταιρείας· δες τις ειδήσεις.)", ""]

def build():
    lines, alerts = [], []
    today = dt.date.today().isoformat()
    lines.append(f"📊 Stock briefing {today}\n")
    all_results = []
    for mkt, syms in CFG["watchlist"].items():
        for s in syms:
            a = analyze(s)
            if not a: lines.append(f"⚠️ {s}: δεν βρέθηκαν δεδομένα"); continue
            a["market"] = mkt
            a["filings"] = sec_filings(s) if mkt == "US" else []
            a["news"] = news(s)
            fm = fundamentals.get_metrics(s, a["price"]) if mkt == "US" else None
            a["fund"], a["fund_pts"] = fm, (fundamentals.quality_points(fm) if fm else 0)
            all_results.append(a)
            time.sleep(0.3)
    if not all_results: return "Δεν υπήρξαν δεδομένα.", "", []
    ai = llm.analyze_news({a["sym"]: [t for t, _ in a["news"]] for a in all_results})
    for a in all_results:
        a["llm"] = ai.get(a["sym"])
        a["score"], a["why"] = sc.score(a, a["llm"])
    import brief, snapshot, ideas, analysts, insiders, upcoming
    lines = []                                    # detail lines (second message)
    ai_note = "LLM (Gemini)" if ai else "λέξεις-κλειδιά (χωρίς GEMINI_API_KEY)"
    # ---- structured data for the compact summary ----
    cev, ai2 = [], {}
    try:
        us = [a["sym"] for a in all_results if a["market"] == "US" and a["sym"] not in ("SPY", "QQQ")]
        cev = sorted(filings.collect(us, days=1), key=lambda x: (not x["urgent"], x["sym"]))
        ai2 = llm.summarize_filings({f"{x['acc']}|{x['item']}": x["snippet"] for x in cev if x.get("snippet")})
    except Exception as ex: print(f"[filings] skipped: {type(ex).__name__}")
    picks = []
    try:
        picks = ideas.pick(all_results, lambda s: upcoming.next_earnings(s, horizon=10), today=dt.date.today(), analyst=analysts.target, insider=insiders.buys)
        import journal; journal.log_many([(f"idea:{p['kind']}", p["sym"], f"score {p['score']}") for p in picks])
    except Exception as ex: print(f"[ideas] skipped: {type(ex).__name__}: {ex}")
    sector_rows, spy20 = [], 0
    try:
        from concurrent.futures import ThreadPoolExecutor
        syms = ["SPY"] + list(SECTORS)
        with ThreadPoolExecutor(max_workers=6) as ex: res = dict(zip(syms, ex.map(analyze, syms)))
        if res.get("SPY"):
            spy20 = res["SPY"]["chg20"]
            sector_rows = sorted([(SECTORS[s], res[s]["chg"], res[s]["chg20"]) for s in SECTORS if res.get(s)], key=lambda r: -r[2])
    except Exception as ex: print(f"[sectors] skipped: {type(ex).__name__}")
    ahead = []
    try: ahead = upcoming.compact(days=7)
    except Exception as ex: print(f"[upcoming] skipped: {type(ex).__name__}")
    facts = []
    for a in all_results:
        L = a["llm"] or {}
        bits = [f"{a['sym']}: {a['chg']:+.1f}% σήμερα, {a['chg20']:+.1f}% 20μ, RSI {a['rsi']:.0f}, score {a['score']}"]
        bits += [d for _, d in a["flags"]]
        if L.get("summary"): bits.append(f"ειδήσεις: {L['summary']} ({L.get('event')}, ρίσκο {L.get('risk')})")
        elif a["news"]: bits.append("τίτλος: " + a["news"][0][0][:100])
        bits += [f"SEC {f[0]}" for f in a["filings"] if f[0] != "4"]
        if a.get("fund"): bits.append("θεμελιώδη: " + fundamentals.notes(a["fund"])[0])
        if len(bits) > 1 or a["score"] >= 70 or a["score"] <= 30: facts.append(" | ".join(bits))
    bullets = llm.digest(facts)
    if not bullets:
        bullets = [f"{a['sym']}: {a['chg']:+.1f}% — δες γιατί ({', '.join(d for _, d in a['flags'][:2])})"
                   for a in sorted(all_results, key=lambda x: -abs(x["chg"]))[:3] if abs(a["chg"]) >= T["big_move_pct"]]
    # ---- what changed since the previous briefing ----
    cur = snapshot.take(all_results, picks); prev = snapshot.previous()
    changes = snapshot.diff(prev, cur)
    try: snapshot.save(cur)
    except Exception as ex: print(f"[snapshot] skipped: {type(ex).__name__}")
    # ---- compact summary (message 1): personal first, sections only when something stands out ----
    import portfolio as pfm, watch, userdata as ud
    by = {a["sym"]: a for a in all_results}
    now = dt.datetime.now(dt.timezone.utc)
    mode = os.environ.get("BRIEF_MODE") or ("morning" if now.hour < 12 else "open" if now.hour < 18 else "evening")
    mode_icon = {"morning": "🌅 ΠΡΩΙ", "open": "🔔 ΑΝΟΙΓΜΑ", "evening": "🌙 ΒΡΑΔΥ"}[mode]
    pf, lv = ud.portfolio(), ud.levels()
    own = [by[s] for s in ud.extra_symbols() if s in by]
    stock_rows = [a for a in all_results if a["sym"] not in ("SPY", "QQQ")]
    red, yellow, pflags = [], [], []
    for a in own:                                        # your own names: 5% moves, targets, stops
        for k, t in watch.signals(a["sym"], a, lv.get(a["sym"]), pf.get(a["sym"])):
            (red if k.startswith(("move:", "stop:hit", "target:hit")) else yellow).append(brief.esc(strip_tags(t)))
            pflags.append(strip_tags(t))
        ne = upcoming.next_earnings(a["sym"], horizon=7) if a["market"] == "US" else None
        if ne and a["sym"] in pf:
            pflags.append(f"{a['sym']}: αποτελέσματα στις {ne[0].strftime('%d/%m')}")
            if (ne[0] - dt.date.today()).days <= 3: yellow.append(brief.esc(f"{a['sym']} αποτελέσματα {ne[0].strftime('%d/%m')}"))
    urgent = [x for x in cev if x["urgent"]]
    if urgent: red.append(brief.esc("Επείγον γεγονός SEC: " + ", ".join(sorted({x["sym"] for x in urgent})[:5])))
    big = [a for a in stock_rows if abs(a["chg"]) >= 3.0]
    if big: yellow.append(brief.esc("Κινήσεις ≥3%: " + ", ".join(f"{a['sym']} {a['chg']:+.0f}%" for a in sorted(big, key=lambda x: -abs(x['chg']))[:5])))
    real_changes = [c for c in changes if not c.startswith(("Πρώτη", "Καμία"))]
    if any(c.startswith("💡 Νέες") for c in real_changes): yellow.append("Νέες ιδέες για μελέτη")
    if red: status = "🔴 <b>Χρειάζεται προσοχή:</b> " + "; ".join(red[:3])
    elif yellow: status = "🟡 <b>Παρακολούθηση:</b> " + "; ".join(yellow[:3])
    else: status = "🟢 <b>Ήρεμη μέρα — τίποτα που να απαιτεί ενέργεια.</b>"
    calm = not red and not yellow
    S = [brief.b(f"📊 BRIEF {mode_icon} · {brief.dstr(now.date())} · {now.strftime('%H:%M')} UTC"), status,
         "🌐 " + brief.esc(brief.regime_line(by.get("SPY"), by.get("QQQ"), (prices("^VIX") or ([0],))[0][-1] or None)) + f" · 🤖 {brief.esc(ai_note)}"]
    if pf and any(s in by for s in pf):
        S.append(pfm.summary_html(pf, by, by.get("SPY"), lv, pflags))
    else:
        S.append("💼 Δεν έχεις θέσεις καταχωρημένες — στείλε στο bot <code>/hold AAPL 10 150</code> και θα βλέπεις εδώ αξία, κέρδος/ζημιά και στόχους.")
    watch_only = [a for a in own if a["sym"] not in pf and abs(a["chg"]) >= 2.0]
    if watch_only: S.append(brief.b("👀 ΔΙΚΕΣ ΣΟΥ ΜΕΤΟΧΕΣ") + "\n" + brief.esc(" · ".join(f"{a['sym']} {a['chg']:+.1f}%" for a in watch_only)))
    if real_changes or mode != "open":
        S.append(brief.b("🔔 ΤΙ ΑΛΛΑΞΕ" + (f" (από {prev['t'][5:]} UTC)" if prev else "")) + "\n" + "\n".join("• " + brief.esc(c) for c in changes))
    if cev:
        rows = []
        for x in cev[:8]:
            sm = (ai2.get(f"{x['acc']}|{x['item']}") or {}).get("summary") or x.get("detail") or ""
            rows.append(f"{'🚨' if x['urgent'] else '▫️'} {brief.esc(x['sym'])} — {brief.esc(x['label'].split(' ', 1)[-1])}: {brief.esc(sm[:110])} {brief.link(x.get('url'), 'SEC')}")
        S.append(brief.b("🏢 ΕΤΑΙΡΙΚΑ ΓΕΓΟΝΟΤΑ (24ω)") + "\n" + "\n".join(rows))
    if mode != "open":
        streaks = {p["sym"]: snapshot.streak(p["sym"], hist=snapshot.load()) for p in picks}
        if picks:
            S.append(brief.b("💡 ΙΔΕΕΣ ΓΙΑ ΜΕΛΕΤΗ") + "\n" + brief.pre(brief.ideas_table(picks, streaks)) + "\n" +
                     "\n".join(f"• {brief.esc(p['sym'])}: " + brief.esc("; ".join((p['risks'][:2] or ["χωρίς ιδιαίτερα ρίσκα στο checklist"]))) for p in picks) +
                     "\n<i>Βεβ = καθαρά checks από 6 · Λίστα = διαδοχικές ενημερώσεις στη λίστα. Checklist, όχι πρόβλεψη/εντολή. Λεπτομέρειες: /profile ΜΕΤΟΧΗ</i>")
        else:
            S.append(brief.b("💡 ΙΔΕΕΣ ΓΙΑ ΜΕΛΕΤΗ") + "\nΚαμία μετοχή δεν περνά σήμερα όλα τα φίλτρα.")
    if big:
        mv = sorted(big, key=lambda a: a["chg"])
        t = brief.movers_table(mv, n=4); S.append(brief.b("📈 ΜΕΓΑΛΕΣ ΚΙΝΗΣΕΙΣ (≥3%)") + "\n" + brief.pre(t))
    sr = [r for r in sector_rows if abs(r[1]) >= 1.0]
    if sr:
        sr = sorted(sr, key=lambda r: -r[1]); S.append(brief.b("🧭 ΚΛΑΔΟΙ ΜΕ ΚΙΝΗΣΗ (≥1%)") + "\n" + brief.pre(brief.sectors_table(sr[:3] + (sr[-3:] if len(sr) > 3 else []), spy20)))
    if mode == "evening" and now.weekday() == 4:
        far = sorted([a for a in stock_rows if a.get("from_high", 0) <= -20], key=lambda a: a["from_high"])[:6]
        if far: S.append(brief.b("📉 ΜΑΚΡΙΑ ΑΠΟ ΥΨΗΛΑ (-20%+)") + "\n" + brief.esc(" · ".join(f"{a['sym']} {a['from_high']:.0f}%" for a in far)))
    if mode != "open" and ahead:
        lim = 9 if mode == "morning" else 5
        lines_ = [f"{brief.dstr(d)} {t}" for d, t in ahead[:lim]]
        extra = []
        for a in own:                                   # earnings of YOUR names, with how the stock reacted last time
            ne = upcoming.next_earnings(a["sym"], horizon=7) if a["market"] == "US" else None
            if ne:
                import history; rs = history.reaction_summary(a["sym"])
                extra.append(f"★ {a['sym']} {brief.dstr(ne[0])} {ne[1]}" + (f" · {rs.replace('τελευταίες ', '').replace(' αντιδράσεις στα αποτελέσματα', ' αντιδρ.')}" if rs else ""))
        S.append(brief.b("📅 ΕΡΧΕΤΑΙ") + "\n" + brief.pre(lines_ + extra))
    if bullets and not calm:
        S.append(brief.b("👀 ΠΡΟΣΟΧΗ") + "\n" + "\n".join("• " + brief.esc(x) for x in bullets[:4]))
    S.append("<i>ℹ️ Ενημερωτικό εργαλείο, όχι επενδυτική συμβουλή." + ("" if calm else " Αναλυτικά ανά μετοχή στο επόμενο μήνυμα.") + "</i>")
    summary = "\n\n".join(S)
    # ---- details (message 2): per-stock blocks ----
    alerts = []
    for a in all_results:
        hot = [t for t in a["news"] if t[1]]
        ma_f = [f for f in a["filings"] if f[0] in ("SC 13D", "SC 13D/A", "SC TO-T", "DEFM14A", "S-4")]
        L = a["llm"] or {}
        fnote, fflags = fundamentals.notes(a["fund"]) if a.get("fund") else ("", [])
        important = a["flags"] or hot or ma_f or any(f[0] == "8-K" for f in a["filings"]) or abs(L.get("sentiment", 0)) >= 2 or L.get("risk") == "high" or a["score"] >= 70 or a["score"] <= 30
        if not important: continue
        block = [f"▪️ {a['sym']}  {a['price']:.2f} {a['cur']}  ({a['chg']:+.1f}% | 5μ {a['chg5']:+.1f}% | 20μ {a['chg20']:+.1f}%) τάση {a['trend']}", f"   Score {a['score']} {sc.label(a['score'])}"]
        if L.get("summary"): block.append(f"   🤖 {L['summary']} [{L.get('event')}, ρίσκο {L.get('risk')}]")
        if fnote: block.append(f"   📊 {fnote}" + (f"  ⚠️ {', '.join(fflags)}" if fflags else ""))
        for _, d in a["flags"]: block.append(f"   • {d}")
        n4 = sum(1 for f in a["filings"] if f[0] == "4")
        if n4: block.append(f"   • {n4} insider filings (Form 4) τις τελευταίες 3 μέρες")
        for f in a["filings"]:
            if f[0] == "4": continue
            note = " ← πιθανή εξαγορά/μεγάλος αγοραστής" if f in ma_f else ""
            block.append(f"   • SEC {f[0]} ({f[1]}){note}")
        for title, tags in hot[:3]:
            icon = {"ma": "🤝", "bad": "⚠️", "good": "✅"}[tags[0]]
            block.append(f"   {icon} {title[:140]}")
        lines += block + [""]
        if any(k in ("BIG_MOVE",) for k, _ in a["flags"]) or ma_f or any("ma" in t[1] or "bad" in t[1] for t in hot) or L.get("risk") == "high" or L.get("event") == "acquisition_rumor":
            alerts.append(f"🚨 {a['sym']} {a['chg']:+.1f}% — " + "; ".join([d for _, d in a['flags']][:2] + [h[0][:90] for h in hot[:1]]))
    details = "📋 ΛΕΠΤΟΜΕΡΕΙΕΣ ΑΝΑ ΜΕΤΟΧΗ\n\n" + "\n".join(lines) if lines and (not calm or "--details" in sys.argv) else ""
    return summary, details, alerts

def telegram(text, html=False):
    """Send to Telegram and REPORT what Telegram answered (so a wrong token / chat id is visible in the run log)."""
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (tok and chat):
        print(f"[Telegram] λείπουν secrets: TELEGRAM_BOT_TOKEN {'OK' if tok else 'ΚΕΝΟ'}, TELEGRAM_CHAT_ID {'OK' if chat else 'ΚΕΝΟ'}")
        return False
    ok = True
    if html:
        import brief; chunks = brief.split_messages(text)
    else: chunks = [text[i:i+3800] for i in range(0, len(text), 3800)]
    for chunk in chunks:
        try:
            data = {"chat_id": chat, "text": chunk, "disable_web_page_preview": "true"}
            if html: data["parse_mode"] = "HTML"
            r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data=data, timeout=20)
            if r.status_code == 400 and html and "parse" in r.text.lower():      # bad markup -> resend as plain text rather than lose the message
                print("[Telegram] HTML σφάλμα — στέλνω ως απλό κείμενο")
                r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data={"chat_id": chat, "text": strip_tags(chunk), "disable_web_page_preview": "true"}, timeout=20)
            if r.status_code != 200:
                ok = False
                hint = {401: "το token είναι λάθος ή ανακλήθηκε", 400: "λάθος chat id (ή κενό μήνυμα)", 403: "το bot δεν έχει ξεκινήσει/έχει μπλοκαριστεί: γράψε /start στο bot", 404: "λάθος token"}.get(r.status_code, "")
                print(f"[Telegram] ΣΦΑΛΜΑ {r.status_code}: {r.json().get('description', r.text[:120]) if r.headers.get('content-type', '').startswith('application/json') else r.text[:120]} → {hint}")
        except requests.RequestException as ex:
            ok = False; print(f"[Telegram] σφάλμα δικτύου: {type(ex).__name__}")
    return ok

def strip_tags(s):
    import re, html as _h
    return _h.unescape(re.sub(r"<[^>]+>", "", s))

if __name__ == "__main__":
    summary, details, alerts = build()
    plain = strip_tags(summary) + ("\n\n" + details if details else "")
    open(os.path.join(HERE, "last_briefing.txt"), "w", encoding="utf-8").write(plain)
    print(plain)
    if "--send" in sys.argv:
        sent = telegram(summary, html=True)
        if details: sent = telegram(details) and sent
        if alerts: telegram("\n".join(alerts))
        print("\n[Telegram]", "στάλθηκε ✅" if sent else "ΔΕΝ στάλθηκε ❌ (δες τη γραμμή ΣΦΑΛΜΑ/λείπουν παραπάνω)")
        if not sent: sys.exit(1)      # κόκκινο run όταν δεν παραδόθηκε, για να φαίνεται αμέσως
