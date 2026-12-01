"""
Work out which ATS a company uses from its careers URL / page HTML, so `unknown` rows in
companies_ats.csv can become scrapable. Workday tenant/site IDs can't be guessed from a name, but
they ARE visible in careers-page links and redirects (https://TENANT.wdN.myworkdayjobs.com/SITE).
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

import requests

import companies as C
from adapters import ADAPTERS, Workday
from planning import UNSUPPORTED

_LOC = r"(?:[a-z]{2}-[A-Za-z]{2}/)?"
_BAD_SLUGS = {"embed", "v1", "js", "static", "assets", "wday", "login"}


def _slug(m):
    return None if m.group(1).lower() in _BAD_SLUGS else m.group(1)


# (platform, regex, ats_id builder -> str | None). Unsupported platforms return "" (no id).
PATTERNS = [
    ("workday", re.compile(r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/" + _LOC + r"([A-Za-z0-9_\-]+)", re.I),
     lambda m: None if m.group(3).lower() in _BAD_SLUGS else f"{m.group(1).lower()}|{m.group(2).lower()}|{m.group(3)}"),
    ("greenhouse", re.compile(r"https?://(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_-]+)", re.I), _slug),
    ("lever", re.compile(r"https?://jobs(?:\.eu)?\.lever\.co/([A-Za-z0-9_-]+)", re.I), _slug),
    ("ashby", re.compile(r"https?://jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)", re.I), _slug),
    ("smartrecruiters", re.compile(r"https?://(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)", re.I), _slug),
    ("oracle", re.compile(r"https?://([a-z0-9.-]+\.oraclecloud\.com)/hcmUI/CandidateExperience/[A-Za-z-]+/sites/([A-Za-z0-9_]+)", re.I),
     lambda m: f"{m.group(1)}|{m.group(2)}"),
    ("icims", re.compile(r"https?://[a-z0-9.-]*icims\.com", re.I), lambda m: ""),
    ("eightfold", re.compile(r"https?://[a-z0-9.-]*eightfold\.ai", re.I), lambda m: ""),
    ("taleo", re.compile(r"https?://[a-z0-9.-]*taleo\.net", re.I), lambda m: ""),
    ("successfactors", re.compile(r"https?://[a-z0-9.-]*successfactors\.(?:com|eu)", re.I), lambda m: ""),
    ("phenom", re.compile(r"phenompeople\.com", re.I), lambda m: ""),
    ("avature", re.compile(r"https?://[a-z0-9.-]*avature\.net", re.I), lambda m: ""),
]
_WD_TRY = ("wd5", "wd1", "wd3", "wd12", "wd501")


def fingerprint(text):
    """-> (platform, ats_id, matched_text) for the first recognised ATS link in text, else None."""
    for plat, rx, build in PATTERNS:
        for m in rx.finditer(text or ""):
            ats = build(m)
            if ats is not None:
                return plat, ats, m.group(0)
    return None


def candidate_urls(row, limit=8):
    out = []
    cands = C.slug_candidates(row["company"], row["ticker"])
    for slug in [c for c in cands if "-" not in c][:2]:
        out += [f"https://careers.{slug}.com", f"https://jobs.{slug}.com",
                f"https://www.{slug}.com/careers", f"https://{slug}.com/careers"]
    return list(dict.fromkeys(out))[:limit]


def _fetch(session, url):
    try:
        r = session.get(url, timeout=20, allow_redirects=True, headers={"Accept": "text/html,*/*"})
    except requests.RequestException:
        return None
    return (r.url, (r.text or "")[:400_000]) if r.status_code == 200 else None


def _mentions(html, company):
    cands = C.slug_candidates(company, "")
    word = (cands[-1] if cands else "")
    return len(word) >= 3 and word in re.sub(r"[^a-z0-9]", "", html[:200_000].lower())


def _workday_tenants(session, row):
    for slug in [c for c in C.slug_candidates(row["company"], row["ticker"]) if "-" not in c][:2]:
        for wd in _WD_TRY:
            got = _fetch(session, f"https://{slug}.{wd}.myworkdayjobs.com/")
            hit = fingerprint(got[0]) if got else None
            if hit and hit[0] == "workday":
                return hit[1], got[0]
    return None


def detect_row(session, row, probe_workday=False, max_urls=8):
    """-> dict of CSV fields to update, or None if nothing was found."""
    given = row.get("careers_url") or ""
    urls = [given] if given and "{query}" not in given else candidate_urls(row, max_urls)
    fallback = None
    for url in urls:
        got = _fetch(session, url)
        if not got:
            continue
        final, html = got
        hit = fingerprint(final) or (fingerprint(html) if given or _mentions(html, row["company"]) else None)
        if hit:
            plat, ats_id, src = hit
            keep_url = final if plat in UNSUPPORTED or not given else given
            return {"ats_platform": plat, "ats_id": ats_id, "careers_url": keep_url,
                    "confidence": "detected", "status": "unverified", "notes": f"detected from {src[:80]}"}
        if not given and fallback is None and re.search(r"career|jobs", html[:200_000], re.I) \
                and _mentions(html, row["company"]):
            fallback = {"ats_platform": "custom", "ats_id": "", "careers_url": final, "confidence": "low",
                        "status": "unverified", "notes": "careers page guessed; no ATS fingerprint"}
    if probe_workday and not given:
        wd = _workday_tenants(session, row)
        if wd:
            return {"ats_platform": "workday", "ats_id": wd[0], "careers_url": "", "confidence": "low",
                    "status": "unverified", "notes": f"workday tenant guessed from {wd[1]}"}
    return fallback


def run(session, rows, workers=8, probe_workday=False, limit=None, log=print):
    targets = [r for r in rows if r["confidence"] != "manual" and (
        r["ats_platform"] == "unknown" or r["ats_platform"] in UNSUPPORTED
        or (r["ats_platform"] == "custom" and r["careers_url"] and "{query}" not in r["careers_url"]))]
    if limit:
        targets = targets[:limit]
    log(f"Detecting platform for {len(targets)} row(s)")

    def one(r):
        try:
            upd = detect_row(session, r, probe_workday)
        except Exception as e:
            r["notes"] = f"detect error: {type(e).__name__}"
            return r, False
        if not upd:
            return r, False
        r.update(upd)
        ad = ADAPTERS.get(r["ats_platform"])
        if ad and r["ats_id"]:                       # verify what we found against the live API
            try:
                r["status"] = "ok" if ad.probe(session, r["ats_id"]) is not None else "failed"
            except Exception:
                r["status"] = "failed"
        return r, True

    with ThreadPoolExecutor(workers) as ex:
        results = list(ex.map(one, targets))
    C.save_csv(rows)
    found = [r for r, ok in results if ok]
    by = {}
    for r in found:
        by[r["ats_platform"]] = by.get(r["ats_platform"], 0) + 1
    log(f"Detected {len(found)}/{len(targets)}: {dict(sorted(by.items(), key=lambda x: -x[1]))}")
    log("Platforms with no adapter are routed to the browser scraper; the most common ones "
        "above are the candidates for a new adapter.")
    return rows
