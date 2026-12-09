"""Remembers the last briefings so the next one can say WHAT CHANGED (score jumps, trend flips, new/removed ideas). Stored in data/snapshot.json."""
import os, json, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "data", "snapshot.json")
KEEP = 12

def load():
    try: return json.load(open(PATH, encoding="utf-8"))
    except Exception: return []

def take(results, picks, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    return {"t": now.strftime("%Y-%m-%d %H:%M"), "ideas": [p["sym"] for p in picks],
            "s": {a["sym"]: [a["score"], round(a["price"], 2), a["trend"], round(a["chg5"], 1)] for a in results}}

def save(snap):
    hist = (load() + [snap])[-KEEP:]
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    json.dump(hist, open(PATH, "w", encoding="utf-8"), separators=(",", ":"))

def diff(prev, cur, min_score=8, limit=8):
    """Human lines describing changes between two snapshots. prev None -> first run."""
    if not prev: return ["Πρώτη καταγραφή — από την επόμενη ενημέρωση θα βλέπεις εδώ τι άλλαξε."]
    out = []; moves = []
    for s, (sc, px, tr, c5) in cur["s"].items():
        p = prev["s"].get(s)
        if not p: continue
        d = sc - p[0]
        if abs(d) >= min_score: moves.append((abs(d), f"{s} score {p[0]}→{sc} ({d:+d})" + (f", τάση {p[2]}→{tr}" if p[2] != tr else "")))
        elif p[2] != tr and (p[2] == "↓" or tr == "↓"): moves.append((abs(d) + 3, f"{s} τάση {p[2]}→{tr} (score {sc})"))
    out += [m for _, m in sorted(moves, reverse=True)[:limit]]
    new = [s for s in cur["ideas"] if s not in prev["ideas"]]; gone = [s for s in prev["ideas"] if s not in cur["ideas"]]
    if new: out.append("💡 Νέες ιδέες για μελέτη: " + ", ".join(new))
    if gone: out.append("💡 Βγήκαν από τις ιδέες: " + ", ".join(gone))
    return out or ["Καμία σημαντική αλλαγή σε score, τάσεις ή ιδέες."]

def previous(now=None, min_hours=5):
    """Latest snapshot at least `min_hours` old (so a re-run minutes later does not compare with itself)."""
    now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    for s in reversed(load()):
        if (now - dt.datetime.strptime(s["t"], "%Y-%m-%d %H:%M")).total_seconds() >= min_hours * 3600: return s
    return None

def streak(sym, hist=None):
    """How many consecutive latest briefings listed `sym` as an idea (0 = new). A stable idea is stronger than a one-day flash."""
    n = 0
    for snap in reversed(hist if hist is not None else load()):
        if sym in snap.get("ideas", []): n += 1
        else: break
    return n
