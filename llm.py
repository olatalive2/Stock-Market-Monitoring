"""News analysis with the Gemini free tier (optional). One request for the whole watchlist.
Needs GEMINI_API_KEY (free, no card: https://aistudio.google.com/app/apikey). Without it the agent
silently falls back to keyword tagging. Model is configurable via GEMINI_MODEL."""
import json, os, time, requests

MODELS = [m for m in (os.environ.get("GEMINI_MODEL"), "gemini-3.5-flash-lite", "gemini-3.8-flash") if m]
MODEL = MODELS[0]
EVENTS = ["bankruptcy", "fraud_investigation", "delisting", "acquisition_deal", "acquisition_rumor", "earnings", "guidance",
          "legal", "regulatory", "analyst", "product", "layoffs_restructuring", "leadership", "macro", "other"]

PROMPT = """You are a cautious financial news analyst. For EACH ticker below you get recent headlines only.
Use ONLY the headlines; never invent facts. If headlines are irrelevant to the company, set sentiment 0.
Return a JSON object mapping ticker -> {{"sentiment": integer -2..2 (-2 very negative, 2 very positive),
"event": one of {events}, "risk": "low"|"medium"|"high", "summary": one short sentence in Greek (max 140 chars)}}.
Treat rumors as rumors (say "φήμες"). Write plain, correct Greek (no Latin letters inside Greek words) but keep ALL company, product and person names and tickers in original Latin spelling (never transliterate them). Do not state more than the headlines literally say; if unclear, say so. Use acquisition_deal only for announced/signed deals, bankruptcy only for filed/declared bankruptcy. Headlines:
{body}"""


USAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "llm_usage.json")

def _budget(count=True):
    """Daily call cap (env LLM_DAILY_CAP, default 120) so we never exceed the free tier. Counter lives in llm_usage.json (cached by Actions).
    Returns False when the cap is reached -> callers fall back to keyword/rule-based logic."""
    import datetime as dt
    cap = int(os.environ.get("LLM_DAILY_CAP", "120")); today = dt.date.today().isoformat()
    try: st = json.load(open(USAGE))
    except Exception: st = {}
    st = {k: v for k, v in st.items() if k >= (dt.date.today() - dt.timedelta(days=35)).isoformat()}
    if st.get(today, 0) >= cap:
        print(f"[llm] daily cap {cap} reached - using fallback"); return False
    if count:
        st[today] = st.get(today, 0) + 1
        try: json.dump(st, open(USAGE, "w"))
        except OSError: pass
    return True

def _generate(payload, key):
    """POST to the first model that answers; key goes in a header (never in the URL/logs).
    Falls through to the next model on 404 (retired) / 429 / 5xx. Returns the response text."""
    last = None
    if not _budget(): raise RuntimeError("daily LLM cap reached")
    for m in MODELS:
        for attempt in range(3):                    # transient overload (429/5xx): wait and retry same model
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                              headers={"x-goog-api-key": key}, json=payload, timeout=90)
            if r.status_code == 404: last = 404; break            # retired model: next one immediately
            if r.status_code == 429 or r.status_code >= 500:
                last = r.status_code
                if attempt < 2: time.sleep(4 * (attempt + 1))
                continue
            r.raise_for_status()
            parts = r.json()["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts)
    raise RuntimeError(f"all models unavailable (last HTTP {last})")

def clean(raw, tickers):
    out = {}
    for t in tickers:
        v = raw.get(t)
        if not isinstance(v, dict): continue
        try: sent = max(-2, min(2, int(v.get("sentiment", 0))))
        except (TypeError, ValueError): sent = 0
        out[t] = {
            "sentiment": sent,
            "event": v.get("event") if v.get("event") in EVENTS else "other",
            "risk": v.get("risk") if v.get("risk") in ("low", "medium", "high") else "low",
            "summary": str(v.get("summary", ""))[:160],
        }
    return out

def analyze_news(headlines):
    """headlines: {ticker: [title,...]} -> {ticker: {...}} ; {} if unavailable (never raises)."""
    key = os.environ.get("GEMINI_API_KEY")
    items = {t: h[:8] for t, h in headlines.items() if h}
    if not key or not items: return {}
    body = "\n".join(f"{t}:\n" + "\n".join(f"  - {h}" for h in hs) for t, hs in items.items())
    payload = {"contents": [{"parts": [{"text": PROMPT.format(events=EVENTS, body=body)}]}],
               "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
    try:
        return clean(json.loads(_generate(payload, key)), items)
    except Exception as e:  # network, quota, bad JSON: degrade gracefully
        print(f"[llm] skipped: {type(e).__name__}")
        return {}


DIGEST_PROMPT = """You write a short daily watch-list note for an investor, in Greek.
Use ONLY the data below; never invent facts or prices. 3 to 6 bullets, each max 160 chars, most important first.
Say what happened, why it matters, and what to watch (risk, upcoming follow-up). Treat rumors as rumors.
No buy/sell advice. Return JSON: {{"bullets": ["...", "..."]}}.
DATA:
{data}"""

def digest(lines):
    """lines: list of short fact strings -> list of bullet strings ([] if unavailable; never raises)."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key or not lines: return []
    payload = {"contents": [{"parts": [{"text": DIGEST_PROMPT.format(data="\n".join(lines[:60]))}]}],
               "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
    try:
        b = json.loads(_generate(payload, key))["bullets"]
        return [str(x)[:200] for x in b if isinstance(x, str)][:6]
    except Exception as e:
        print(f"[llm] digest skipped: {type(e).__name__}")
        return []


COMMENT_PROMPT = """You are a careful market analyst writing a weekly review in Greek for a private investor.
Use ONLY the data below; never invent numbers, events or causes. Where the cause is not in the data or headlines, say it is unclear.
Structure as short lines with these labels, in this order:
1) "Τι έγινε:" 2-3 lines  2) "Αλλαγές:" what changed vs the prior weeks/month  3) "Τι να κοιτάξεις:" 3-4 concrete items
4) "Ιδέες για έρευνα:" up to 4 names/sectors worth researching, with the data-based reason AND the main risk of each
5) "Προσοχή / τι να αποφύγεις:" up to 4 items with reason  6) "Όρια:" one line stating this is not advice and the data is delayed.
Plain correct Greek; keep company/product/person names and tickers in original Latin spelling (never transliterate). Return JSON: {{"lines": ["...", "..."]}}.
DATA:
{data}"""

def commentary(report_text):
    """Weekly analyst commentary -> list of lines ([] if unavailable; never raises)."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key or not report_text: return []
    payload = {"contents": [{"parts": [{"text": COMMENT_PROMPT.format(data=report_text[:14000])}]}],
               "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
    try:
        lines = json.loads(_generate(payload, key))["lines"]
        return [str(x)[:400] for x in lines if isinstance(x, str)][:20]
    except Exception as e:
        print(f"[llm] commentary skipped: {type(e).__name__}")
        return []


FILING_PROMPT = """You analyse SEC 8-K excerpts for an investor. For EACH excerpt return an object with:
"summary": 1-2 sentences in Greek (max 280 chars). For executive changes state WHO (name), which POSITION, left or joined, effective date, stated reason.
  For deals state the parties, what is bought/sold/merged, price/size if stated. Keep ALL company, product and person names in their original Latin spelling (never transliterate).
"major_exec_change": true ONLY if the CEO, CFO, COO, CTO, President or (executive) Chair of THIS company leaves, is newly appointed, or is promoted into such a role.
  false for: appointment/retirement of a board member (non-executive director), a Vice President or other lower officer, compensation/bonus matters, or when a C-suite title only describes someone's PAST career.
"ma_deal": true ONLY if THIS company agrees to acquire another business, to be acquired, or to merge. false for credit facilities, loans, notes, warrants, licences, financing, partnerships.
Use ONLY the excerpt; never invent facts. Return JSON: {{"<id>": {{"summary": "...", "major_exec_change": true/false, "ma_deal": true/false}}, ...}}.
EXCERPTS:
{data}"""

def summarize_filings(items):
    """items: {id: excerpt} -> {id: greek summary} ({} if unavailable; never raises)."""
    key = os.environ.get("GEMINI_API_KEY")
    items = {k: v[:1500] for k, v in items.items() if v}
    if not key or not items: return {}
    body = "\n".join(f"[{k}]\n{v}\n" for k, v in items.items())
    payload = {"contents": [{"parts": [{"text": FILING_PROMPT.format(data=body)}]}],
               "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
    try:
        raw = json.loads(_generate(payload, key)); out = {}
        for k, v in raw.items():
            if k in items and isinstance(v, dict):
                out[k] = {"summary": str(v.get("summary", ""))[:320],
                          "major": v.get("major_exec_change") if isinstance(v.get("major_exec_change"), bool) else None,
                          "ma": v.get("ma_deal") if isinstance(v.get("ma_deal"), bool) else None}
        return out
    except Exception as e:
        print(f"[llm] filings summary skipped: {type(e).__name__}")
        return {}

OUTLOOK_PROMPT = """From the earnings press release below, extract in Greek what MANAGEMENT itself states about the future:
guidance numbers (revenue/EPS/margins/capex), targets, strategic priorities, major investments, risks they mention.
Use ONLY the text. If no guidance or targets are stated, say so plainly. Never add analyst opinions or invented numbers.
Plain correct Greek. Keep ALL company, product and person names in their original Latin spelling (never transliterate). Return JSON: {{"summary": ["bullet", ...]}} with 3-6 bullets, each max 220 chars.
RELEASE ({sym}):
{text}"""

def summarize_outlook(sym, text):
    """Management outlook bullets from a press release -> list of strings ([] if unavailable; never raises)."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key or not text: return []
    payload = {"contents": [{"parts": [{"text": OUTLOOK_PROMPT.format(sym=sym, text=text[:14000])}]}],
               "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
    try:
        b = json.loads(_generate(payload, key))["summary"]
        return [str(x)[:260] for x in b if isinstance(x, str)][:6]
    except Exception as e:
        print(f"[llm] outlook skipped: {type(e).__name__}")
        return []
