"""Build companies_ats.csv: top 500 by market cap (companiesmarketcap.com) + careers-site platform."""
from __future__ import annotations

import csv
import difflib
import io
import os
import re
from concurrent.futures import ThreadPoolExecutor

from bs4 import BeautifulSoup

from adapters import ADAPTERS, Greenhouse, Lever, Ashby, SmartRecruiters
from seeds import SEEDS

CSV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "companies_ats.csv")
FIELDS = ["rank", "company", "ticker", "country", "market_cap_usd", "ats_platform", "ats_id",
          "careers_url", "confidence", "status", "notes"]
BASE = "https://companiesmarketcap.com"
KEEP_ON_REBUILD = ("manual", "detected")   # hand edits and `detect` results survive `companies`


# -------------------------------------------------------------- top-500 list
def fetch_top(session, n=500):
    rows = _from_csv_download(session, n) or _from_html(session, n)
    if not rows:
        raise RuntimeError("Could not read companiesmarketcap.com (network blocked or layout changed).")
    return rows[:n]


def _from_csv_download(session, n):
    try:
        r = session.get(f"{BASE}/?download=csv", timeout=30)
        if r.status_code != 200 or "Rank" not in r.text[:200]:
            return None
        out = []
        for d in csv.DictReader(io.StringIO(r.text)):
            out.append({"rank": int(d["Rank"]), "company": d["Name"].strip(), "ticker": d["Symbol"].strip(),
                        "country": d.get("country", ""), "market_cap_usd": d.get("marketcap", "")})
        return sorted(out, key=lambda x: x["rank"])[:n]
    except Exception:
        return None


def _from_html(session, n):
    out = []
    for page in range(1, (n // 100) + 2):
        url = BASE + ("/" if page == 1 else f"/page/{page}/")
        try:
            r = session.get(url, timeout=30)
        except Exception:
            break
        if r.status_code != 200:
            break
        soup = BeautifulSoup(r.text, "lxml")
        for tr in soup.select("table tbody tr"):
            name = tr.select_one(".company-name")
            code = tr.select_one(".company-code")
            rank = tr.select_one(".rank-td")
            if not (name and rank):
                continue
            tds = tr.find_all("td")
            out.append({"rank": int(rank.get("data-sort") or rank.get_text(strip=True)),
                        "company": name.get_text(strip=True),
                        "ticker": code.get_text(strip=True) if code else "",
                        "country": tds[-1].get_text(strip=True) if tds else "",
                        "market_cap_usd": tds[3].get("data-sort", "") if len(tds) > 3 else ""})
        if len(out) >= n:
            break
    return sorted(out, key=lambda x: x["rank"])[:n]


# ------------------------------------------------------------- ATS detection
_SUFFIX = re.compile(r"\b(inc|corp|corporation|holdings?|group|co|ltd|plc|company|the|sa|ag|nv|"
                     r"se|spa|llc|lp|limited|class [a-c])\b\.?", re.I)


def slug_candidates(name, ticker):
    base = re.sub(r"[^a-z0-9 ]", " ", _SUFFIX.sub(" ", name.lower().replace("&", " and ")))
    words = base.split()
    cands = []
    if words:
        cands += ["".join(words), "-".join(words), words[0]]
    if ticker and 2 < len(ticker) < 8:
        cands.append(ticker.lower())
    seen = set()
    return [c for c in cands if c and not (c in seen or seen.add(c))]


def _name_match(a, b):
    a, b = re.sub(r"[^a-z0-9]", "", a.lower()), re.sub(r"[^a-z0-9]", "", b.lower())
    return bool(a and b) and (a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() > 0.75)


def probe_company(session, row):
    """Try Greenhouse / SmartRecruiters (name-verified) then Lever / Ashby (slug-only, low confidence)."""
    for slug in slug_candidates(row["company"], row["ticker"]):
        for adapter in (Greenhouse, SmartRecruiters):
            got = adapter.probe(session, slug)
            if got is not None and _name_match(got, row["company"]):
                return adapter.name, slug, "high"
    for slug in slug_candidates(row["company"], row["ticker"])[:2]:
        for adapter in (Lever, Ashby):
            if adapter.probe(session, slug) is not None:
                return adapter.name, slug, "low"
    return None


def classify(session, row, probe=True):
    seed = SEEDS.get(row["ticker"].upper())
    if seed:
        plat, ats_id, url = seed
        return {"ats_platform": plat, "ats_id": ats_id, "careers_url": url, "confidence": "seed",
                "status": "unverified", "notes": ""}
    if probe:
        hit = probe_company(session, row)
        if hit:
            return {"ats_platform": hit[0], "ats_id": hit[1], "careers_url": "", "confidence": hit[2],
                    "status": "ok", "notes": "auto-detected"}
    return {"ats_platform": "unknown", "ats_id": "", "careers_url": "", "confidence": "none",
            "status": "needs-manual", "notes": "run `python main.py detect` or set ats_platform/ats_id/careers_url by hand"}


def load_csv(path=CSV_PATH):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_csv(rows, path=CSV_PATH):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def build(session, n=500, probe=True, workers=8, log=print):
    top = fetch_top(session, n)
    existing = {r["ticker"]: r for r in load_csv()}
    log(f"Fetched {len(top)} companies from companiesmarketcap.com")

    def one(row):
        old = existing.get(row["ticker"])
        if old and old.get("confidence") in KEEP_ON_REBUILD:      # keep hand edits / detect results
            return {**row, **{k: old.get(k, "") for k in FIELDS[5:]}}
        return {**row, **classify(session, row, probe)}

    with ThreadPoolExecutor(workers) as ex:
        rows = list(ex.map(one, top))
    save_csv(rows)
    by = {}
    for r in rows:
        by[r["ats_platform"]] = by.get(r["ats_platform"], 0) + 1
    log(f"Wrote {CSV_PATH}\nPlatform counts: {dict(sorted(by.items(), key=lambda x: -x[1]))}")
    return rows


def verify(session, rows, workers=8, log=print):
    """Probe every API-adapter row; mark status ok/failed."""
    def one(r):
        ad = ADAPTERS.get(r["ats_platform"])
        if not ad or not r["ats_id"]:
            return r
        try:
            r["status"] = "ok" if ad.probe(session, r["ats_id"]) is not None else "failed"
        except Exception as e:
            r["status"] = "failed"
            r["notes"] = f"probe error: {type(e).__name__}"
        return r

    with ThreadPoolExecutor(workers) as ex:
        rows = list(ex.map(one, rows))
    save_csv(rows)
    bad = [r["company"] for r in rows if r["status"] == "failed"]
    log(f"verify: {sum(r['status'] == 'ok' for r in rows)} ok, {len(bad)} failed: {bad}")
    return rows
