"""News analysis with the Gemini free tier (optional). One request for the whole watchlist.
Needs GEMINI_API_KEY (free, no card: https://aistudio.google.com/app/apikey). Without it the agent
silently falls back to keyword tagging. Model is configurable via GEMINI_MODEL."""
import json, os, requests

MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
EVENTS = ["bankruptcy", "fraud_investigation", "delisting", "acquisition_deal", "acquisition_rumor", "earnings", "guidance",
          "legal", "regulatory", "analyst", "product", "layoffs_restructuring", "leadership", "macro", "other"]

PROMPT = """You are a cautious financial news analyst. For EACH ticker below you get recent headlines only.
Use ONLY the headlines; never invent facts. If headlines are irrelevant to the company, set sentiment 0.
Return a JSON object mapping ticker -> {{"sentiment": integer -2..2 (-2 very negative, 2 very positive),
"event": one of {events}, "risk": "low"|"medium"|"high", "summary": one short sentence in Greek (max 140 chars)}}.
Treat rumors as rumors (say "φήμες"). Use acquisition_deal only for announced/signed deals, bankruptcy only for filed/declared bankruptcy. Headlines:
{body}"""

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
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    payload = {"contents": [{"parts": [{"text": PROMPT.format(events=EVENTS, body=body)}]}],
               "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
    try:
        r = requests.post(url, params={"key": key}, json=payload, timeout=90)
        r.raise_for_status()
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        return clean(json.loads(text), items)
    except Exception as e:  # network, quota, bad JSON: degrade gracefully
        print(f"[llm] skipped: {type(e).__name__}")
        return {}
