#!/usr/bin/env python3
"""Company event radar. Free sources: SEC 8-K item codes (official, structured) + news headlines
classified by Gemini (optional). Alerts on NEW events only. Not investment advice."""
import json, os, sys, time, hashlib, datetime as dt
import agent, llm, filings

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "events_state.json")
MAX_ALERTS = 15

# 8-K item -> (severity, ελληνική περιγραφή, κατεύθυνση)   severity: critical / important
ITEMS = {
    "1.03": ("critical", "ΠΤΩΧΕΥΣΗ / αναδιοργάνωση (Chapter 11)", "neg"),
    "3.01": ("critical", "Ειδοποίηση διαγραφής / παραβίασης κανόνων χρηματιστηρίου", "neg"),
    "4.02": ("critical", "Τα οικονομικά αποτελέσματα ΔΕΝ είναι αξιόπιστα (restatement)", "neg"),
    "2.04": ("critical", "Επίσπευση/ενεργοποίηση χρεών (triggering event)", "neg"),
    "5.01": ("critical", "Αλλαγή ελέγχου της εταιρείας", "neu"),
    "1.02": ("important", "Λήξη σημαντικής συμφωνίας", "neg"),
    "1.01": ("important", "Νέα σημαντική συμφωνία (πιθανή εξαγορά/συνεργασία)", "neu"),
    "2.01": ("important", "Ολοκλήρωση εξαγοράς ή πώλησης περιουσιακών", "neu"),
    "2.02": ("important", "Ανακοίνωση αποτελεσμάτων", "neu"),
    "2.05": ("important", "Κόστη αναδιάρθρωσης / απολύσεις", "neg"),
    "2.06": ("important", "Απομείωση αξίας (impairment)", "neg"),
    "3.02": ("important", "Έκδοση νέων μετοχών (αραίωση)", "neg"),
    "5.02": ("important", "Αλλαγή σε ανώτατο στέλεχος/διοίκηση", "neu"),
    "1.05": ("important", "Κυβερνοεπίθεση (material cybersecurity incident)", "neg"),
}
NEWS_CRITICAL = {"bankruptcy", "fraud_investigation", "delisting", "acquisition_deal", "acquisition_rumor", "layoffs_restructuring", "regulatory", "legal"}
EV_NAME = {"bankruptcy": "πτώχευση", "fraud_investigation": "έρευνα/απάτη", "delisting": "διαγραφή", "acquisition_deal": "συμφωνία εξαγοράς",
           "acquisition_rumor": "φήμες εξαγοράς", "layoffs_restructuring": "απολύσεις/αναδιάρθρωση", "regulatory": "ρυθμιστικό", "legal": "νομικό"}

def severity(items):
    """Highest severity among item codes -> ('critical'|'important'|None, [descriptions])."""
    found = [(ITEMS[i]) for i in items if i in ITEMS]
    if not found: return None, []
    sev = "critical" if any(f[0] == "critical" for f in found) else "important"
    return sev, [f"{i}: {ITEMS[i][1]}" for i in items if i in ITEMS]

def sec_events(sym, days=2):
    cik = agent.cik_map().get(sym)
    if not cik: return []
    r = agent.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=agent.SEC_UA)
    if not r: return []
    rec = r.json()["filings"]["recent"]
    cutoff = dt.date.today() - dt.timedelta(days=days)
    out = []
    for form, date, items, acc, doc in zip(rec["form"], rec["filingDate"], rec["items"], rec["accessionNumber"], rec["primaryDocument"]):
        if form != "8-K" or dt.date.fromisoformat(date) < cutoff: continue
        codes = [c.strip() for c in items.split(",") if c.strip()]
        sev, desc = severity(codes)
        if sev:
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"
            out.append(dict(sym=sym, date=date, acc=acc, sev=sev, desc=desc, url=url))
    time.sleep(0.12)
    return out

STRONG = {"πτώχευση": ["bankruptcy", "chapter 11", "files for bankruptcy", "insolvency", "πτώχευση"],
          "διαγραφή": ["delisting", "delisted", "διαγραφή από"],
          "συμφωνία εξαγοράς": ["to acquire", "agrees to buy", "merger agreement", "definitive agreement", "takeover bid", "tender offer", "δημόσια πρόταση"],
          "έρευνα/απάτη": ["sec investigation", "doj investigation", "fraud", "subpoena", "class action", "αγωγή"],
          "απολύσεις": ["layoffs", "job cuts", "restructuring plan"],
          "προειδοποίηση κερδών": ["profit warning", "cuts guidance", "lowers guidance", "guidance cut"]}

def strong_hit(title):
    low = title.lower()
    for name, words in STRONG.items():
        if any(w in low for w in words): return name
    return None

def hid(sym, title): return hashlib.sha1(f"{sym}|{title}".encode()).hexdigest()[:12]

def load_state():
    try: st = json.load(open(STATE))
    except Exception: st = {}
    return {"filings": st.get("filings", {}), "news": st.get("news", {})}

def prune(st, today, keep_days=7):
    cut = (dt.date.fromisoformat(today) - dt.timedelta(days=keep_days)).isoformat()
    for k in ("filings", "news"): st[k] = {i: d for i, d in st[k].items() if d >= cut}

def pick_new(items, seen, key):
    return [x for x in items if key(x) not in seen]

def llm_worthy(ev):
    return ev and (ev.get("event") in NEWS_CRITICAL and (ev.get("risk") in ("medium", "high") or abs(ev.get("sentiment", 0)) >= 1)
                   or abs(ev.get("sentiment", 0)) >= 2 or ev.get("risk") == "high")

def fkey(x): return f"F|{x['acc']}|{x['item']}|{x.get('detail', '')}"

def filings_check(symbols_us, send=True, days=2):
    """Instant detector. Sends URGENT events right away (separate message); returns (urgent_texts, other_events)."""
    today = dt.date.today().isoformat()
    st = load_state()
    cfg = agent.CFG.get("insider", {})
    seen_acc = {k.split("|")[1] for k in st["filings"] if k.startswith("F|")}
    allev = filings.collect_feed(symbols_us, seen_acc, min_buy=cfg.get("min_buy_usd", 100_000), min_sell=cfg.get("min_sell_usd", 10_000_000))
    for acc in filings.LAST_PROCESSED: st["filings"][f"F|{acc}|done"] = today          # never look at this filing again
    new = pick_new(allev, st["filings"], fkey)
    ai = llm.summarize_filings({fkey(x): x["snippet"] for x in new if x.get("snippet")})
    urgent, other = [], []
    for x in new:
        st["filings"][fkey(x)] = today
        v = ai.get(fkey(x)) or {}
        if x["urgent"] and x["item"] == "5.02" and v.get("major") is False:            # LLM can only DOWNGRADE a regex hit
            x["urgent"] = False; x["label"] = "👔 Αλλαγή μέλους ΔΣ / μη κορυφαίου στελέχους"
        if x["urgent"] and x["item"] in ("1.01", "2.01") and v.get("ma") is False:
            x["urgent"] = False; x["label"] = "📝 Νέα συμφωνία (όχι εξαγορά/συγχώνευση)"
        (urgent if x["urgent"] else other).append(x)
    order = lambda x: (0 if x["item"] in filings.CRIT else 1)
    urgent.sort(key=order)
    texts = [filings.format_event(x, (ai.get(fkey(x)) or {}).get("summary")) for x in urgent[:MAX_ALERTS]]
    try:
        import journal; journal.log_many([(f"filing:{x['item']}:{x['label'].split(' ', 1)[-1][:40]}", x["sym"], x.get("detail", "")) for x in urgent + other])
    except Exception: pass
    prune(st, today); json.dump(st, open(STATE, "w"))
    if texts:
        msg = "🚨 ΑΜΕΣΗ ΕΝΗΜΕΡΩΣΗ — " + dt.datetime.now(dt.timezone.utc).strftime("%H:%M") + " UTC\n\n" + "\n┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n".join(texts) + "\n\nℹ️ Όχι επενδυτική συμβουλή."
        print(msg)
        if send: agent.telegram(msg)
    else: print("Κανένα νέο επείγον εταιρικό γεγονός.")
    return texts, other

def run(symbols_us, symbols_all, send=True):
    """symbols_us: wide US universe for filings; symbols_all: watchlist for news/8-K earnings lines."""
    today = dt.date.today().isoformat()
    st = load_state(); alerts = []
    # 1) SEC: instant detector (urgent ones are sent immediately), non-urgent go into this radar message
    urgent_texts, other = filings_check(symbols_us, send=send)
    st = load_state()                      # filings_check updated the shared state
    for x in other:
        alerts.append((2, filings.format_event(x)))
    # earnings (2.02) and other covered 8-K items not handled by the detector
    for s in [x for x in symbols_all if x in set(symbols_us)][:120]:
        for e in pick_new(sec_events(s), st["filings"], lambda x: x["acc"]):
            if all(not d.split(":")[0] in filings.ITEM_TEXT for d in e["desc"]):
                alerts.append((2, f"📄 {s} — 8-K ({e['date']})\n   " + "\n   ".join(e["desc"]) + f"\n   🔗 {e['url']}"))
            st["filings"][e["acc"]] = today
    # 2) News headlines (all symbols), only headlines not seen before
    fresh = {}
    for s in symbols_all:
        new = [(t, tags) for t, tags in agent.news(s) if hid(s, t) not in st["news"]]
        if new: fresh[s] = new
        time.sleep(0.2)
    ai = llm.analyze_news({s: [t for t, _ in n] for s, n in fresh.items()})
    for s, n in fresh.items():
        for t, _ in n: st["news"][hid(s, t)] = today
        ev = ai.get(s)
        if llm_worthy(ev):
            tag = EV_NAME.get(ev["event"], ev["event"])
            try:
                import journal; journal.log(f"news:{ev['event']}", s, ev.get("summary", ""))
            except Exception: pass
            alerts.append((1 if ev.get("risk") == "high" or ev["event"] in ("bankruptcy", "fraud_investigation", "delisting") else 3,
                           f"📰 {s} — {tag} (sentiment {ev['sentiment']:+d}, ρίσκο {ev['risk']})\n   🤖 {ev['summary']}\n   • {n[0][0][:130]}\n   🔗 {agent.LINKS.get(n[0][0], '')}"))
        elif not ai:  # no LLM: only STRONG phrases, to avoid noise
            for t, _ in n:
                hit = strong_hit(t)
                if hit:
                    alerts.append((4, f"📰 {s} — {hit} (λέξεις-κλειδιά, χωρίς LLM)\n   • {t[:140]}")); break
    prune(st, today); json.dump(st, open(STATE, "w"))
    alerts.sort(key=lambda x: x[0])
    shown = [a[1] for a in alerts[:MAX_ALERTS]]
    extra = len(alerts) - len(shown)
    if not shown: print("Κανένα νέο γεγονός."); return []
    text = f"🛰️ Radar γεγονότων {dt.datetime.now(dt.timezone.utc).strftime('%H:%M')} UTC\n\n" + "\n┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n".join(shown)
    if extra > 0: text += f"\n\n… και {extra} ακόμα (λιγότερο σημαντικά)."
    text += "\n\nℹ️ Όχι επενδυτική συμβουλή."
    print(text)
    if send: agent.telegram(text)
    return shown

if __name__ == "__main__":
    import scan, alerts
    if alerts.is_quiet(): print("Ήσυχες ώρες (23:00-08:00 Αθήνα) — τα νέα γεγονότα θα σταλούν το πρωί."); sys.exit(0)
    run(list(scan.universe(["US"])), list(scan.watchlist(["US"])))
    try:
        import radar; radar.run()          # analysts, FDA, macro for your names
    except Exception as ex: print(f"[radar] skipped: {type(ex).__name__}: {ex}")
