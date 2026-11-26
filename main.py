from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import companies as C
from adapters import ADAPTERS, make_session
from browser import scrape_custom
from filters import (find_salary, in_window, is_entry_level, location_ok, match_keyword)
from report import to_record, write_report

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")


def process(session, row, hours, max_years):
    """Fetch one company's listings, filter, enrich survivors. Returns (jobs, error)."""
    ad = ADAPTERS[row["ats_platform"]]
    now = datetime.now(timezone.utc)
    try:
        listing = ad.fetch(session, row["company"], row["ats_id"])
    except Exception as e:
        return [], f"{type(e).__name__}: {e}"
    keep = []
    for j in listing:
        j.extra["keyword"] = match_keyword(j.title)
        if not j.extra["keyword"] or not is_entry_level(j.title):
            continue
        if not in_window(j.posted, j.date_only, hours, now):
            continue
        keep.append(j)
    return finalize(session, ad, keep, hours, max_years, now), None


def finalize(session, ad, jobs, hours, max_years, now=None):
    """Detail call for survivors (exact date, salary, description), then re-check the filters."""
    now = now or datetime.now(timezone.utc)
    out = []
    for j in jobs:
        if hasattr(ad, "enrich"):
            try:
                ad.enrich(session, j)
            except Exception:
                pass
        if not in_window(j.posted, j.date_only, hours, now):
            continue
        if not location_ok(j.location):
            continue
        if not is_entry_level(j.title, j.description, max_years):
            continue
        if not j.salary:
            j.salary = find_salary(j.description)
        out.append(j)
    return out


def cmd_companies(a):
    C.build(make_session(), a.top, probe=not a.no_probe, workers=a.workers)


def cmd_verify(a):
    rows = C.load_csv()
    if not rows:
        sys.exit("companies_ats.csv not found - run: python main.py companies")
    C.verify(make_session(), rows, workers=a.workers)


def cmd_scrape(a):
    rows = C.load_csv()
    if not rows:
        sys.exit("companies_ats.csv not found - run: python main.py companies")
    if a.company:
        rows = [r for r in rows if a.company.lower() in r["company"].lower()]
    if a.limit:
        rows = rows[:a.limit]
    api_rows, custom_rows, seen_keys = [], [], set()
    for r in rows:
        if r["ats_platform"] in ADAPTERS:
            if r["confidence"] == "low" and not a.include_low_confidence:
                continue
            if r["status"] == "failed":
                continue
            key = (r["ats_platform"], r["ats_id"])           # GOOG/GOOGL style duplicates
            if key in seen_keys:
                continue
            seen_keys.add(key)
            api_rows.append(r)
        elif r["ats_platform"] == "custom" and r["careers_url"]:
            custom_rows.append(r)
    print(f"Scraping {len(api_rows)} API-based and {len(custom_rows)} browser-based careers sites "
          f"(window: {a.hours}h)")

    session = make_session()
    jobs, errors = [], []
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(process, session, r, a.hours, a.max_years): r for r in api_rows}
        for i, f in enumerate(as_completed(futs), 1):
            r = futs[f]
            got, err = f.result()
            jobs += got
            if err:
                errors.append((r["company"], err))
            print(f"  [{i}/{len(api_rows)}] {r['company']}: {len(got)} match(es)" + (f"  ERROR {err}" if err else ""))

    if custom_rows and not a.no_browser:
        raw = scrape_custom(custom_rows, headless=not a.show_browser)
        now = datetime.now(timezone.utc)
        raw = [j for j in raw if is_entry_level(j.title) and in_window(j.posted, j.date_only, a.hours, now)
               and location_ok(j.location)]
        for j in raw:
            j.extra["keyword"] = match_keyword(j.title)
        jobs += raw
        print(f"  [browser] {len(raw)} match(es)")

    uniq = {}
    for j in jobs:
        uniq.setdefault(j.url or (j.company, j.title, j.location), j)
    now = datetime.now()
    records = [to_record(j, now) for j in uniq.values()]
    paths = write_report(records, OUT, a.hours)
    print(f"\n{len(records)} entry-level cyber job(s) -> {paths['html']}")
    if errors:
        print(f"{len(errors)} company error(s); run `python main.py verify` to re-check platform entries.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("companies")
    c.add_argument("--top", type=int, default=500)
    c.add_argument("--no-probe", action="store_true", help="seed list only, skip ATS auto-detection")
    c.add_argument("--workers", type=int, default=8)
    c.set_defaults(fn=cmd_companies)
    v = sub.add_parser("verify")
    v.add_argument("--workers", type=int, default=8)
    v.set_defaults(fn=cmd_verify)
    s = sub.add_parser("scrape")
    s.add_argument("--hours", type=int, default=24)
    s.add_argument("--company", help="only companies whose name contains this text")
    s.add_argument("--limit", type=int, help="only the first N companies (by rank)")
    s.add_argument("--workers", type=int, default=8)
    s.add_argument("--max-years", type=int, default=None,
                   help="drop jobs whose description requires more than N years (off by default)")
    s.add_argument("--include-low-confidence", action="store_true")
    s.add_argument("--no-browser", action="store_true", help="skip Playwright (custom) sites")
    s.add_argument("--show-browser", action="store_true", help="run Chromium with a visible window")
    s.set_defaults(fn=cmd_scrape)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
