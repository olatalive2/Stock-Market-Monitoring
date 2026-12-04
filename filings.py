#!/usr/bin/env python3
"""Instant corporate-event detector from SEC filings (free, official): executive changes (8-K 5.02),
deals/mergers (8-K 1.01/2.01, SC TO-T, DEFM14A, S-4, SC 13D), bankruptcy etc., and large insider purchases (Form 4).
Reads the filing text itself, so alerts say WHO/WHAT, not just 'there is a filing'. US companies only."""
import re, html, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET
import agent

CRIT = {"1.03": "ΠΤΩΧΕΥΣΗ / Chapter 11", "3.01": "Ειδοποίηση διαγραφής από το χρηματιστήριο", "4.02": "Τα οικονομικά αποτελέσματα ΔΕΝ είναι αξιόπιστα (restatement)",
        "2.04": "Επίσπευση χρεών", "5.01": "Αλλαγή ελέγχου της εταιρείας", "1.05": "Κυβερνοεπίθεση"}
ITEM_TEXT = {"5.02", "1.01", "2.01", "2.05", "2.06", "3.02"} | set(CRIT)
OTHER_FORMS = {"SC TO-T": "Δημόσια πρόταση εξαγοράς (tender offer)", "SC 14D9": "Απάντηση του ΔΣ σε δημόσια πρόταση", "DEFM14A": "Πρόταση συγχώνευσης προς μετόχους",
               "S-4": "Καταχώριση συγχώνευσης/εξαγοράς", "425": "Ανακοίνωση σχετική με συγχώνευση/εξαγορά",
               "SCHEDULE 13D": "Μεγάλος αγοραστής/ακτιβιστής (≥5% μετοχών)", "SCHEDULE 13D/A": "Αλλαγή θέσης μεγάλου μετόχου/ακτιβιστή",
               "SC 13D": "Μεγάλος αγοραστής/ακτιβιστής (≥5% μετοχών)", "SC 13D/A": "Αλλαγή θέσης μεγάλου μετόχου/ακτιβιστή"}
CSUITE = re.compile(r"chief\s+(executive|financial|operating|technology|accounting|legal|revenue|commercial|product|information)\s+officer|\bC[EFOT]O\b|(?<!vice )(?<!vice-)(?<!vice\s\s)\bpresident\b|\bchair(man|woman|person)?\b|general counsel", re.I)
DEPART = re.compile(r"resign|step(ping|s)?\s+down|retire|terminat|depart|leav(e|ing)|not\s+(stand|seek)\s+for\s+re-?election|cease\s+to\s+serve|removed", re.I)
APPOINT = re.compile(r"appoint|elect(ed)?\s+(as|to)|named\s|join(ed|s)\s|succeed|selected\s+as|promot", re.I)
MA_STRONG = re.compile(r"agreement\s+and\s+plan\s+of\s+merger|merger\s+agreement|(stock|share|asset|equity|unit)\s+purchase\s+agreement|business\s+combination\s+agreement|"
                       r"(to|will|agreed\s+to)\s+acquire|acquisition\s+of\s+(all|the|substantially)|tender\s+offer|take-?private|to\s+be\s+acquired", re.I)
FINANCING = re.compile(r"credit\s+(agreement|facility)|term\s+loan|revolving|indenture|senior\s+notes|notes\s+due|warrants?|convertible|underwriting|at-the-market|line\s+of\s+credit|license\s+agreement", re.I)
DIRECTOR_ONLY = re.compile(r"(appointed|elected|named)\s+[^.]{0,160}?\b(to|as\s+a\s+(member|director)\s+(of|on))\b[^.]{0,60}?(board|director)", re.I)
OFFICER_ACTION = re.compile(r"(chief\s+\w+\s+officer|\bCEO\b|\bCFO\b|\bCOO\b|\bpresident\b|general\s+counsel)[^.]{0,120}(resign|step|retire|terminat|depart|succeed)|"
                            r"(resign|step|retire|terminat|depart|succeed)[^.]{0,120}(chief\s+\w+\s+officer|\bCEO\b|\bCFO\b|\bCOO\b|\bpresident\b)|"
                            r"(appointed|named|promoted|elected)[^.]{0,80}(as|to)\s+(the\s+)?(company.s\s+)?(new\s+)?(interim\s+)?(chief\s+\w+\s+officer|\bCEO\b|\bCFO\b|\bCOO\b|president|chair)", re.I)
BUYBACK = re.compile(r"repurchase|buyback", re.I)
TITLE_NAMES = [("Chief Executive Officer", "CEO"), ("Chief Financial Officer", "CFO"), ("Chief Operating Officer", "COO"), ("Chief Technology Officer", "CTO"),
               ("Chief Accounting Officer", "Chief Accounting Officer"), ("General Counsel", "General Counsel"), ("Chair", "Chair")]

def strip_html(t): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()

def item_section(text, code, limit=900):
    """Text of '<Item code> ...' up to the next Item/signature. Skips table-of-contents style matches."""
    best = ""
    def clean(x): return re.sub(r"^[\s.\-–:()a-z]{0,6}(Costs Associated With Exit or Disposal Activities|Departure of Directors[^.]*|Entry into a Material Definitive Agreement|Completion of Acquisition or Disposition of Assets|Bankruptcy or Receivership|Changes in Control of Registrant)\.?\s*", "", x.lstrip(" .:–-"), flags=re.I)
    for m in re.finditer(r"Item\s*" + re.escape(code), text, re.I):
        seg = text[m.end(): m.end() + 6000]
        end = re.search(r"Item\s*\d\.\d\d|SIGNATURE", seg, re.I)
        seg = seg[: end.start()] if end else seg
        seg = re.sub(r"^[\s.\-–:]*[A-Z][^.]{10,200}?\.\s", "", seg, count=1) if len(seg) > 40 and seg.lstrip().startswith(("Departure", "Entry", "Completion", "Costs", "Material", "Unregistered", "Bankruptcy", "Notice", "Non-Reliance", "Changes", "Creation")) else seg
        seg = clean(seg)
        if len(seg.strip()) > len(best): best = seg.strip()
    return best[:limit]

def classify_502(snip):
    dep, app = bool(DEPART.search(snip)), bool(APPOINT.search(snip))
    major = bool(CSUITE.search(snip))
    pos = [(m.start(), short) for full, short in TITLE_NAMES for m in [re.search(re.escape(full), snip, re.I)] if m]
    titles = [short for _, short in sorted(pos)]
    board = bool(re.search(r"\bdirector\b|board of directors", snip, re.I)) and not major
    if board and app and not re.search(r"resign|step(ping|s)?\s+down|not\s+(stand|seek)", snip, re.I): label = "🆕 Νέο μέλος ΔΣ"
    elif board and dep and not app: label = "🚪 Αποχώρηση μέλους ΔΣ"
    elif dep and app: label = "🔄 Αλλαγή στελέχους (αποχώρηση + διάδοχος)"
    elif dep: label = "🚪 Αποχώρηση στελέχους"
    elif app: label = "🆕 Νέο στέλεχος"
    else: label = "👔 Αλλαγή διοίκησης/αποζημίωσης"
    # a plain compensation/bonus note is not an urgent leadership change; neither is a board seat for someone who merely HAS a C-suite past
    urgent = major and (dep or app)
    if DIRECTOR_ONLY.search(snip) and not OFFICER_ACTION.search(snip): urgent = False
    return dict(label=label, urgent=urgent, titles=titles[:3])

def parse_form4(xml_text):
    """Return list of open-market transactions: dicts(owner, role, code, shares, price, value, acquired)."""
    try: root = ET.fromstring(xml_text)
    except ET.ParseError: return []
    owner = (root.findtext(".//reportingOwner/reportingOwnerId/rptOwnerName") or "").strip()
    rel = root.find(".//reportingOwner/reportingOwnerRelationship")
    role = []
    if rel is not None:
        if (rel.findtext("isOfficer") or "").strip() in ("1", "true"): role.append((rel.findtext("officerTitle") or "Officer").strip())
        if (rel.findtext("isDirector") or "").strip() in ("1", "true"): role.append("Director")
        if (rel.findtext("isTenPercentOwner") or "").strip() in ("1", "true"): role.append("10% owner")
    out = []
    for t in root.findall(".//nonDerivativeTransaction"):
        code = (t.findtext("transactionCoding/transactionCode") or "").strip()
        try:
            sh = float(t.findtext("transactionAmounts/transactionShares/value") or 0)
            px = float(t.findtext("transactionAmounts/transactionPricePerShare/value") or 0)
        except ValueError: continue
        ad = (t.findtext("transactionAmounts/transactionAcquiredDisposedCode/value") or "").strip()
        out.append(dict(owner=owner, role=", ".join(role) or "insider", code=code, shares=sh, price=px, value=sh * px, acquired=(ad == "A")))
    return out

def big_trades(trades, min_buy, min_sell):
    """Aggregate per owner: open-market purchases (P) >= min_buy; open-market sales (S) >= min_sell."""
    agg = {}
    for t in trades:
        if t["code"] not in ("P", "S"): continue
        a = agg.setdefault((t["owner"], t["role"], t["code"]), dict(shares=0, value=0))
        a["shares"] += t["shares"]; a["value"] += t["value"]
    out = []
    for (owner, role, code), a in agg.items():
        if (code == "P" and a["value"] >= min_buy) or (code == "S" and a["value"] >= min_sell):
            out.append(dict(owner=owner, role=role, code=code, **a))
    return out

def doc_url(cik, acc, doc): return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"

LAST_PROCESSED = set()   # accession numbers examined in the last collect() (callers store them to avoid refetching)

def _subs(sym):
    cik = agent.cik_map().get(sym)
    if not cik: return sym, None, None
    r = agent.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=agent.SEC_UA)
    return sym, cik, (r.json()["filings"]["recent"] if r else None)

def collect(symbols, days=2, min_buy=100_000, min_sell=10_000_000, seen_acc=frozenset(), only_acc=None):
    """All notable filings of the last `days` days -> list of event dicts. Filings in seen_acc are skipped without fetching."""
    cutoff = dt.date.today() - dt.timedelta(days=days)
    evs = []; LAST_PROCESSED.clear()
    agent.cik_map()
    with ThreadPoolExecutor(max_workers=5) as ex: subs = list(ex.map(_subs, symbols))   # SEC allows ~10 req/s
    for sym, cik, rec in subs:
        if not rec: continue
        for form, date, items, acc, doc in zip(rec["form"], rec["filingDate"], rec["items"], rec["accessionNumber"], rec["primaryDocument"]):
            if dt.date.fromisoformat(date) < cutoff or acc in seen_acc: continue
            if only_acc is not None and acc not in only_acc: continue
            if form not in ("8-K", "4") and form not in OTHER_FORMS: continue
            LAST_PROCESSED.add(acc)
            url = doc_url(cik, acc, doc)
            base = dict(sym=sym, date=date, acc=acc, url=url)
            if form == "8-K":
                codes = [c.strip() for c in items.split(",") if c.strip()]
                want = [c for c in codes if c in ITEM_TEXT]
                if not want: continue
                rr = agent.get(url, headers=agent.SEC_UA); time.sleep(0.12)
                text = strip_html(rr.text) if rr else ""
                for c in want:
                    snip = item_section(text, c)
                    e = dict(base, kind=f"8-K {c}", item=c, snippet=snip, urgent=False)
                    if c == "5.02":
                        k = classify_502(snip); e.update(label=k["label"], urgent=k["urgent"], titles=k["titles"])
                    elif c in CRIT:
                        e.update(label="🚨 " + CRIT[c], urgent=True)
                    elif c in ("1.01", "2.01"):
                        ma = bool(MA_STRONG.search(snip)) and not (FINANCING.search(snip) and not re.search(r"merger\s+agreement|agreement\s+and\s+plan\s+of\s+merger|(stock|share|asset)\s+purchase\s+agreement", snip, re.I))
                        e.update(label=("🤝 Συμφωνία εξαγοράς/συγχώνευσης" if ma else ("✅ Ολοκλήρωση συναλλαγής" if c == "2.01" else "📝 Νέα σημαντική συμφωνία (χρηματοδότηση/άλλη)")),
                                 urgent=ma or (c == "2.01" and not FINANCING.search(snip)))
                    elif c == "2.05": e.update(label="📉 Αναδιάρθρωση / απολύσεις", urgent=True)
                    elif c == "2.06": e.update(label="📉 Απομείωση αξίας (impairment)", urgent=False)
                    else: e.update(label="🧾 Έκδοση νέων μετοχών (αραίωση)", urgent=False)
                    evs.append(e)
            elif form in OTHER_FORMS:
                evs.append(dict(base, kind=form, item=form, snippet="", label="🤝 " + OTHER_FORMS[form], urgent=True))
            elif form == "4":
                xml_doc = re.sub(r"^xsl[^/]*/", "", doc)
                rr = agent.get(doc_url(cik, acc, xml_doc), headers=agent.SEC_UA); time.sleep(0.12)
                if not rr: continue
                for b in big_trades(parse_form4(rr.text), min_buy, min_sell):
                    buy = b["code"] == "P"
                    evs.append(dict(base, kind="Form 4", item="4", snippet="", urgent=buy and bool(re.search(r"CEO|CFO|Chief|President|Chair", b["role"], re.I)) or b["value"] >= 1_000_000 and buy,
                                    label=("💰 Insider ΑΓΟΡΑ" if buy else "💸 Insider πώληση (συχνά προγραμματισμένη)"),
                                    detail=f"{b['owner']} ({b['role']}): {b['shares']:,.0f} μετοχές, ≈ ${b['value']:,.0f}"))
    return evs

def format_event(e, summary=None):
    head = f"{e['label']} — {e['sym']} ({e['date']})"
    body = []
    if e.get("detail"): body.append(e["detail"])
    if summary: body.append("🤖 " + summary)
    elif e.get("snippet"): body.append(e["snippet"].lstrip(" .:–-")[:320] + ("…" if len(e["snippet"]) > 320 else ""))
    if e.get("titles"): body.append("Θέση: " + ", ".join(e["titles"]))
    body.append("🔗 " + e["url"])
    return head + "\n   " + "\n   ".join(body)


def collect_feed(universe_syms, seen_acc, min_buy=100_000, min_sell=10_000_000):
    """Wide coverage: new SEC feed entries for ALL universe companies -> events (same classification as collect()).
    Only companies that actually have a relevant new filing cost extra requests."""
    import feed
    cm = agent.cik_map(); rev = {cm[s]: s for s in universe_syms if s in cm}
    entries = feed.latest(set(rev), seen_acc)
    LAST_PROCESSED.clear()
    need = {}                                   # symbol -> set(acc) that need a full look
    for e in entries:
        LAST_PROCESSED.add(e["acc"])
        if e["form"] == "8-K" and not (set(e["items"]) & (ITEM_TEXT | {"2.02"})): continue     # irrelevant 8-K (e.g. only 7.01/9.01)
        need.setdefault(rev[e["cik"]], set()).add(e["acc"])
    evs = []
    for sym, accs in need.items():
        evs += collect([sym], days=3, min_buy=min_buy, min_sell=min_sell, seen_acc=frozenset(), only_acc=accs)
    processed = set(LAST_PROCESSED) | {e["acc"] for e in entries}
    LAST_PROCESSED.clear(); LAST_PROCESSED.update(processed)
    return evs
