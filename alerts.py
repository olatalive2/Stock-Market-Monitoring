"""Alert hygiene shared by every real-time job: quiet hours (Athens 23:00-08:00) and per-day de-duplication,
so more frequent checks never mean more spam. State lives in alert_state.json (kept between runs by the Actions cache)."""
import os, json, datetime as dt
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "alert_state.json")
QUIET_FROM, QUIET_TO = 23, 8

def athens(now=None): return (now or dt.datetime.now(dt.timezone.utc)).astimezone(ZoneInfo("Europe/Athens"))
def is_quiet(now=None):
    h = athens(now).hour
    return h >= QUIET_FROM or h < QUIET_TO

def _load(path):
    try: return json.load(open(path, encoding="utf-8"))
    except Exception: return {}

def seen(key, day=None, path=STATE):
    return _load(path).get(key) == (day or dt.date.today().isoformat())

def mark(keys, day=None, path=STATE):
    day = day or dt.date.today().isoformat()
    st = {k: v for k, v in _load(path).items() if v >= (dt.date.fromisoformat(day) - dt.timedelta(days=3)).isoformat()}
    for k in ([keys] if isinstance(keys, str) else keys): st[k] = day
    json.dump(st, open(path, "w", encoding="utf-8"))

def fresh(items, day=None, path=STATE):
    """items: [(key, text)] -> only the ones not already sent today."""
    return [(k, t) for k, t in items if not seen(k, day, path)]

def send(items, header="", html=False, path=STATE, now=None):
    """Send new alerts as ONE message. Quiet hours -> nothing sent AND nothing marked (so they go out later if still true). Returns number sent."""
    if is_quiet(now): print(f"[alerts] ήσυχες ώρες — {len(items)} ειδοποιήσεις σε αναμονή"); return 0
    new = fresh(items, path=path)
    if not new: return 0
    import agent
    text = (header + "\n" if header else "") + "\n\n".join(t for _, t in new)
    if agent.telegram(text, html=html): mark([k for k, _ in new], path=path); return len(new)
    return 0
