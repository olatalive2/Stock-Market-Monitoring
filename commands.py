#!/usr/bin/env python3
"""Telegram commands (polled every few minutes by the Commands workflow). Only YOUR chat (TELEGRAM_CHAT_ID) is obeyed.
/help · /profile NVDA · /add TICKER · /remove TICKER · /list · /hold AAPL [shares] [avg cost] · /unhold AAPL · /portfolio · /ideas · /sectors · /target AAPL 400 · /stop AAPL 320 · /levels · /clear AAPL · /accuracy"""
HTML = "<!--html-->"          # replies starting with this marker are sent with parse_mode=HTML
import os, sys, io, json, contextlib, requests
import agent, userdata

HELP = """🤖 Εντολές
/profile NVDA — πλήρες προφίλ εταιρείας (ιστορικό, αναλυτές)
/add TICKER — πρόσθεσε μετοχή στην παρακολούθηση
/remove TICKER — αφαίρεσέ την
/list — τι παρακολουθείς και τι έχεις στο χαρτοφυλάκιο
/hold AAPL 10 150 — καταχώρισε θέση (τεμάχια, μέση τιμή αγοράς: προαιρετικά)
/unhold AAPL — αφαίρεσε θέση
/portfolio — αναφορά χαρτοφυλακίου τώρα
/ideas — ιδέες για μελέτη τώρα
/sectors — κλάδοι σήμερα
/target AAPL 400 — ειδοποίηση όταν η τιμή φτάσει/πλησιάσει τον στόχο
/stop AAPL 320 — ειδοποίηση όταν πλησιάσει/αγγίξει το στοπ
/levels — οι στόχοι και τα στοπ σου
/clear AAPL — σβήσε στόχο και στοπ
/accuracy — πόσο καλά πήγαν οι ειδοποιήσεις και οι ιδέες
Οι εντολές εκτελούνται μέσα σε λίγα λεπτά (όχι αμέσως)."""

def api(method, **p):
    """POST to the Telegram Bot API; retries transient network errors (GitHub runners sometimes get 'Connection reset by peer')."""
    import time
    tok = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    for i in range(4):
        try: return requests.post(f"https://api.telegram.org/bot{tok}/{method}", data=p, timeout=30)
        except requests.RequestException as ex:
            if i == 3: raise
            print(f"[commands] δίκτυο ({type(ex).__name__}), νέα προσπάθεια {i + 1}/3"); time.sleep(2 * (i + 1))

def num(x):
    try: return float(x.replace(",", "."))
    except Exception: return None

def handle(text):
    """Return the reply text for one command (pure-ish: only touches data/*.json and free data sources)."""
    parts = text.strip().split(); cmd = parts[0].lower().split("@")[0] if parts else ""
    args = [p.upper() for p in parts[1:2]]; sym = args[0] if args else ""
    if cmd in ("/start", "/help"): return HELP
    if cmd in ("/add", "/remove", "/profile", "/hold", "/unhold", "/target", "/stop", "/clear") and not userdata.valid(sym):
        return f"Γράψε ένα έγκυρο ticker, π.χ. {cmd} AAPL"
    if cmd == "/add": return f"✅ Προστέθηκε το {sym} (θα το δεις στα briefing και τα scan από την επόμενη εκτέλεση)." if userdata.add_watch(sym) else f"{sym} είναι ήδη στη λίστα σου."
    if cmd == "/remove": return f"🗑️ Αφαιρέθηκε το {sym}." if userdata.remove_watch(sym) else f"Το {sym} δεν ήταν στη δική σου λίστα (οι βασικές μετοχές του bot μένουν)."
    if cmd == "/list":
        w, p = userdata.watchlist(), userdata.portfolio()
        return "👀 Δικές σου μετοχές: " + (", ".join(w) or "—") + "\n💼 Χαρτοφυλάκιο: " + (", ".join(f"{s}" + (f" ({v['shares']:g} τεμ.)" if v.get("shares") else "") for s, v in p.items()) or "—")
    if cmd == "/hold":
        sh = num(parts[2]) if len(parts) > 2 else None; cost = num(parts[3]) if len(parts) > 3 else None
        userdata.hold(sym, sh, cost); return f"💼 Καταχωρήθηκε {sym}" + (f": {sh:g} τεμάχια" if sh else "") + (f" με μέση τιμή {cost:g}" if cost else "") + ". Θα τη δεις στο /portfolio."
    if cmd == "/unhold": return f"✅ Αφαιρέθηκε η θέση {sym}." if userdata.unhold(sym) else f"Δεν είχες θέση στο {sym}."
    if cmd in ("/target", "/stop"):
        px = num(parts[2]) if len(parts) > 2 else None
        if not px or px <= 0: return f"Γράψε και την τιμή, π.χ. {cmd} {sym} {'400' if cmd == '/target' else '320'}"
        userdata.set_level(sym, "target" if cmd == "/target" else "stop", px)
        return f"{'🎯 Στόχος' if cmd == '/target' else '🛑 Στοπ'} για {sym}: {px:g}. Θα ειδοποιηθείς όταν η τιμή το πλησιάσει (2%) ή το αγγίξει."
    if cmd == "/clear": return f"🧹 Σβήστηκαν στόχος/στοπ για {sym}." if userdata.clear_levels(sym) else f"Δεν είχες στόχο ή στοπ για {sym}."
    if cmd == "/levels":
        lv = userdata.levels()
        return "\n".join(f"{s}: στόχος {v.get('target', '–')} · στοπ {v.get('stop', '–')}" for s, v in sorted(lv.items())) or "Δεν έχεις στόχους/στοπ. Π.χ. /target AAPL 400 ή /stop AAPL 320"
    if cmd == "/accuracy":
        import journal; return journal.report(35, "Ιδέες & ειδοποιήσεις (τελευταίες ~5 εβδομάδες)")
    if cmd == "/portfolio":
        import portfolio, brief
        s, d = portfolio.build()
        return HTML + s + "\n\n" + brief.esc(d) if s else d
    if cmd == "/sectors":
        return "\n".join(agent.sectors_block()) or "Δεν βρέθηκαν δεδομένα κλάδων."
    if cmd == "/ideas":
        import ideas, upcoming, analysts, insiders, fundamentals, score as sc
        res = []
        for s in [x for x in agent.CFG["watchlist"]["US"] if x not in ("SPY", "QQQ")]:
            a = agent.analyze(s)
            if not a: continue
            a.update(market="US", filings=[], news=[])
            fm = fundamentals.get_metrics(s, a["price"]); a.update(fund=fm, fund_pts=fundamentals.quality_points(fm) if fm else 0, llm=None)
            a["score"], a["why"] = sc.score(a, None); res.append(a)
        import datetime as dt
        return "\n".join(ideas.format_ideas(ideas.pick(res, lambda s: upcoming.next_earnings(s, horizon=10), today=dt.date.today(), analyst=analysts.target, insider=insiders.buys))) + "\n(Χωρίς ανάλυση ειδήσεων — για την πλήρη εικόνα δες το briefing.)"
    if cmd == "/profile":
        import history, profile
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            d = history.profile_doc(sym)
            if d and not history.load(sym): history.save(d)     # keep it: next time it is instant
            if d: profile.show(sym)
        out = buf.getvalue().strip()
        if not out: return f"Δεν βρήκα δεδομένα για το {sym} (μόνο εταιρείες ΗΠΑ με SEC filings)."
        try:
            import analysts as an; px = (d.get("price") or {}).get("last"); l = an.line(an.target(sym, px))
            if l: out += "\n🎓 " + l
            import insiders, upcoming
            ib = insiders.buys(sym)
            if ib: out += "\n" + insiders.line(ib)
            ne = upcoming.next_earnings(sym, horizon=30)
            if ne: out += f"\n⏰ Επόμενα αποτελέσματα: {ne[0].strftime('%d/%m')} ({ne[1]})"
        except Exception: pass
        return out
    return "Δεν κατάλαβα την εντολή. Στείλε /help για τη λίστα."

def run():
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (os.environ.get("TELEGRAM_BOT_TOKEN") and chat): print("[commands] λείπουν secrets"); return 1
    try: r = api("getUpdates", timeout=0, allowed_updates=json.dumps(["message"]))
    except requests.RequestException as ex: print(f"[commands] σφάλμα δικτύου: {type(ex).__name__} — επόμενη εκτέλεση"); return 0
    if r.status_code != 200:
        try: desc = r.json().get("description", "")
        except ValueError: desc = r.text[:150]
        hint = {409: "κάποιο άλλο σύστημα διαβάζει τα μηνύματα του ίδιου bot (άλλο bot script ή webhook): χρησιμοποίησε ξεχωριστό bot για τα stocks",
                401: "λάθος TELEGRAM_BOT_TOKEN", 404: "λάθος TELEGRAM_BOT_TOKEN"}.get(r.status_code, "")
        print(f"[commands] ΣΦΑΛΜΑ Telegram getUpdates {r.status_code}: {desc} → {hint}"); return 1
    ups = r.json().get("result", [])
    print(f"[commands] νέα μηνύματα: {len(ups)}")
    if not ups: print("[commands] καμία νέα εντολή"); return 0
    last = max(u["update_id"] for u in ups)
    try: api("getUpdates", offset=last + 1, timeout=0)             # acknowledge FIRST: a crashing command can never loop forever
    except requests.RequestException as ex:
        print(f"[commands] δεν επιβεβαιώθηκαν τα μηνύματα ({type(ex).__name__}) — θα ξαναδοκιμάσω στην επόμενη εκτέλεση"); return 0   # nothing processed, nothing lost
    for u in ups:
        m = u.get("message") or {}; text = (m.get("text") or "").strip()
        if str((m.get("chat") or {}).get("id")) != chat or not text.startswith("/"): continue     # ignore strangers and plain chat
        try: reply = handle(text)
        except Exception as ex: reply = f"⚠️ Σφάλμα στην εντολή ({type(ex).__name__}). Δοκίμασε ξανά ή στείλε /help."
        print(f"[commands] {text.split()[0]} -> {len(reply)} χαρακτήρες")
        if reply.startswith(HTML): agent.telegram(reply[len(HTML):], html=True)
        else: agent.telegram(reply)
    return 0

if __name__ == "__main__":
    sys.exit(run())
