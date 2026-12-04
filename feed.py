#!/usr/bin/env python3
"""SEC 'latest filings' Atom feed (free, all companies, ~1 request per page). Lets us watch ~1500 companies for new
8-K / Form 4 / merger filings without polling each company. Entry summaries already include the 8-K item codes."""
import re, html
import agent

TYPES = {"8-K": 3, "4": 3, "SC TO-T": 1, "SC 14D9": 1, "DEFM14A": 1, "S-4": 1, "425": 1, "SCHEDULE 13D": 1, "SCHEDULE 13D/A": 1}   # type -> max pages of 100
ROLES = {"Filer", "Issuer", "Subject"}          # the company itself (not the reporting person / filing agent)

def parse(xml):
    """Atom text -> [dict(form, cik, acc, role, items, updated)]"""
    out = []
    for e in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
        t = html.unescape(re.search(r"<title>(.*?)</title>", e, re.S).group(1))
        m = re.match(r"(.+?) - (.+) \((\d{10})\) \((\w[\w ]*)\)\s*$", t.strip())
        if not m: continue
        form, name, cik, role = m.groups()
        summ = html.unescape(re.search(r"<summary[^>]*>(.*?)</summary>", e, re.S).group(1)) if "<summary" in e else ""
        acc = re.search(r"AccNo:</b>\s*([\d-]+)", summ)
        if not acc: continue
        items = re.findall(r"Item\s+(\d\.\d\d)", summ)
        upd = re.search(r"<updated>(.*?)</updated>", e)
        out.append(dict(form=form, name=name, cik=cik, acc=acc.group(1), role=role, items=items, updated=upd.group(1) if upd else ""))
    return out

def fetch_type(typ, pages):
    res = []
    for p in range(pages):
        url = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=" + typ.replace(" ", "+") +
               f"&company=&dateb=&owner=include&start={p * 100}&count=100&output=atom")
        r = agent.get(url, headers=agent.SEC_UA)
        if not r: break
        got = parse(r.text); res += got
        if len(got) < 90: break                    # last page reached
    return res

def latest(ciks, seen_acc=frozenset(), types=TYPES):
    """New feed entries (not in seen_acc) belonging to companies whose 10-digit CIK is in `ciks`. Deduplicated by accession."""
    out, got = [], set()
    for typ, pages in types.items():
        for e in fetch_type(typ, pages):
            if e["role"] in ROLES and e["cik"] in ciks and e["acc"] not in seen_acc and e["acc"] not in got:
                got.add(e["acc"]); out.append(e)
    return out
