"""Compact, scannable Telegram layout: HTML (bold headers, monospace tables, short links) instead of walls of text."""
import html, datetime as dt

DAYS = ["Δε", "Τρ", "Τε", "Πε", "Πα", "Σα", "Κυ"]
def esc(s): return html.escape(str(s), quote=False)
def b(s): return f"<b>{esc(s)}</b>"
def pre(lines): return "<pre>" + esc("\n".join(lines)) + "</pre>" if lines else ""
def link(url, text="πηγή"): return f'<a href="{html.escape(url, quote=True)}">{esc(text)}</a>' if url else ""
def dstr(d): return f"{DAYS[d.weekday()]} {d.strftime('%d/%m')}"
def pct(x, w=6): return f"{x:+.1f}%".rjust(w)
def arrow(x): return "▲" if x > 0.05 else "▼" if x < -0.05 else "•"

def movers_table(results, n=4):
    """Top gainers/losers today as a monospace table."""
    rs = [a for a in results if a["sym"] not in ("SPY", "QQQ")]
    srt = sorted(rs, key=lambda a: a["chg"])
    up, dn = [a for a in srt[::-1] if a["chg"] > 0][:n], [a for a in srt if a["chg"] < 0][:n]
    rows = up + ([None] if up and dn else []) + dn
    L = ["Μετοχή    Τιμή    Ημ.   5ημ.  Sc"]
    for a in rows:
        if a is None: L.append("-" * 33); continue
        L.append(f"{a['sym'][:6]:<6} {a['price']:>8.2f} {pct(a['chg'], 6)} {pct(a['chg5'], 6)} {a['score']:>3} {a['trend']}")
    return L

def ideas_table(picks, streaks=None):
    """Sc = attention score; Βεβ = clean checks out of 6; Λίστα = consecutive briefings on the list; Αναλ = analysts' upside."""
    import re
    streaks = streaks or {}
    L = ["Μετοχή   Sc  Βεβ  Λίστα  Αναλ."]
    for p in picks:
        up = next((x for x in p["pro"] if x.startswith("αναλυτές")), "")
        m = re.search(r"\(([+-]\d+)% από τώρα\)", up)
        n = streaks.get(p["sym"], 0)
        L.append(f"{p['sym'][:6]:<6} {p['score']:>4} {p.get('conf', '?')}/{p.get('conf_total', 6)} {('νέα' if n == 0 else f'{n+1}×'):>6} {((m.group(1) + '%') if m else '—'):>6}" + (" insider+" if any('insiders' in x for x in p['pro']) else ""))
    return L

def sectors_table(rows, spy20):
    """rows: [(name, chg_today, chg20)] best->worst."""
    L = ["Κλάδος                 Ημ.   vs S&P/μήνα"]
    for n, c, c20 in rows: L.append(f"{n[:20]:<20} {pct(c, 6)}  {pct(c20 - spy20, 7)}")
    return L

def regime_line(spy, qqq, vix, breadth=None):
    p = []
    if spy: p.append(f"S&P {spy['chg']:+.1f}% {arrow(spy['chg'])}")
    if qqq: p.append(f"Nasdaq {qqq['chg']:+.1f}%")
    if vix: p.append(f"VIX {vix:.0f} ({'φόβος' if vix >= 25 else 'ήρεμη' if vix < 17 else 'μέτρια'})")
    return " · ".join(p)

def split_messages(text, limit=3800):
    """Split on blank lines so a <pre> block or a tag is never cut in half."""
    out, cur = [], ""
    for block in text.split("\n\n"):
        if cur and len(cur) + len(block) + 2 > limit: out.append(cur); cur = block
        else: cur = f"{cur}\n\n{block}" if cur else block
    if cur: out.append(cur)
    return out
