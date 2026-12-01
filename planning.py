"""Decide which companies.csv rows get scraped (and how), and explain every row that doesn't."""
from __future__ import annotations

import json
import os
from collections import Counter

from adapters import ADAPTERS

# Platforms we recognise but have no API adapter for. With a careers_url they fall back to the
# generic browser scraper instead of being silently ignored.
UNSUPPORTED = {"icims", "eightfold", "taleo", "successfactors", "phenom", "avature"}

REASONS = {
    "unknown": "platform unknown (run `detect` or edit the CSV)",
    "low_confidence": "low confidence (slug-only match; --include-low-confidence to use)",
    "failed": "`verify` marked it failed",
    "duplicate": "duplicate of another row (same platform + id)",
    "no_url": "no careers_url / no adapter for this platform",
    "missing_id": "API platform but ats_id is blank",
}


def plan_rows(rows, include_low=False):
    """-> (api_rows, browser_rows, skipped[(row, code)])."""
    api, browser, skipped, seen = [], [], [], {}
    for r in rows:
        plat, low = r["ats_platform"], r.get("confidence") == "low"
        if plat in ADAPTERS:
            key = (plat, r["ats_id"])
            if not r["ats_id"]:
                skipped.append((r, "missing_id"))
            elif low and not include_low:
                skipped.append((r, "low_confidence"))
            elif r.get("status") == "failed":
                skipped.append((r, "failed"))
            elif key in seen:
                skipped.append((r, "duplicate"))
            else:
                seen[key] = r["company"]
                api.append(r)
        elif plat == "custom" or plat in UNSUPPORTED:
            if not r.get("careers_url"):
                skipped.append((r, "no_url"))
            elif low and not include_low:
                skipped.append((r, "low_confidence"))
            else:
                browser.append(r)
        else:
            skipped.append((r, "unknown"))
    return api, browser, skipped


def report_coverage(rows, outdir, include_low=False, show=25, log=print):
    api, browser, skipped = plan_rows(rows, include_low)
    log(f"Rows: {len(rows)}   API-scraped: {len(api)}   browser-scraped: {len(browser)}   "
        f"skipped: {len(skipped)}")
    log("\nRows by platform label: " + str(dict(Counter(r["ats_platform"] for r in rows).most_common())))
    log("\nSkipped by reason:")
    for code, n in Counter(c for _, c in skipped).most_common():
        log(f"  {n:4d}  {REASONS[code]}")
    log(f"\nHighest-ranked skipped companies (first {show}):")
    for r, code in sorted(skipped, key=lambda x: int(x[0]["rank"] or 9999))[:show]:
        log(f"  #{r['rank']:>4} {r['company'][:34]:34} {r['ats_platform']:16} {code}")
    path = os.path.join(outdir, "last_run.json")
    if not os.path.exists(path):
        log("\nNo previous scrape (output/last_run.json missing).")
        return
    with open(path, encoding="utf-8") as f:
        last = json.load(f)
    bad = [c for c in last["companies"] if c.get("error")]
    partial = [c for c in last["companies"] if not c.get("error") and c["http_failure_count"]]
    enr = [c for c in last["companies"] if c["enrich_failure_count"]]
    log(f"\nLast run {last['finished']} (window {last['hours']}h): {len(last['companies'])} companies, "
        f"{len(bad)} errored, {len(partial)} with partial HTTP failures, {len(enr)} with failed detail calls")
    for c in bad[:show]:
        log(f"  ERROR   {c['company']}: {c['error']}")
    for c in partial[:show]:
        log(f"  PARTIAL {c['company']}: {c['http_failure_count']} failed request(s), e.g. {c['http_failures'][0]}")
    for c in enr[:show]:
        log(f"  DETAIL  {c['company']}: {c['enrich_failure_count']} detail call(s) failed "
            f"(salary/date/location may be missing)")
