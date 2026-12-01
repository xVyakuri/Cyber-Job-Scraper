"""
Entry-level cybersecurity job scraper for the careers sites of the top-N companies by market cap.

  python main.py companies   build companies_ats.csv (top 500 + ATS platform guess)
  python main.py verify      probe every API row, mark failures
  python main.py detect      find the ATS for unknown/unsupported rows from their careers pages
  python main.py coverage    show which rows are scraped/skipped and errors from the last run
  python main.py scrape      scrape, filter, write output/latest.html (+ csv/json)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import companies as C
import dedupe
import detect
import state
from adapters import ADAPTERS, Workday, make_session
from browser import scrape_custom
from diagnostics import DIAG
from filters import (find_salary, in_window, is_entry_level, is_intern, location_ok, match_keyword)
from planning import REASONS, plan_rows, report_coverage
from report import to_record, write_report
from robots import Robots

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
DEFAULT_MAX_YEARS = 3
log = logging.getLogger("jobscraper")


def process(session, row, hours, max_years, exclude_interns=True):
    """Fetch one company's listings, filter, enrich survivors. Returns (jobs, error)."""
    ad = ADAPTERS[row["ats_platform"]]
    now = datetime.now(timezone.utc)
    DIAG.begin(row["company"])
    try:
        listing = ad.fetch(session, row["company"], row["ats_id"])
    except Exception as e:
        log.error("[%s] listing failed: %s: %s", row["company"], type(e).__name__, e)
        return [], f"{type(e).__name__}: {e}"
    keep = []
    for j in listing:
        j.extra["keyword"] = match_keyword(j.title)
        if not j.extra["keyword"] or not is_entry_level(j.title):
            continue
        if exclude_interns and is_intern(j.title):
            continue
        if not in_window(j.posted, j.date_only, hours, now):
            continue
        keep.append(j)
    return finalize(session, ad, keep, hours, max_years, now), None


def finalize(session, ad, jobs, hours, max_years, now=None):
    """Detail call for survivors (exact date, salary, description, full location), then re-check filters.
    A failed detail call is logged and counted (never silently dropped); the job is kept with what we have."""
    now = now or datetime.now(timezone.utc)
    out = []
    for j in jobs:
        if hasattr(ad, "enrich"):
            try:
                ad.enrich(session, j)
            except Exception as e:
                j.extra["enrich_failed"] = True
                DIAG.enrich_failure(j.url, f"{type(e).__name__}: {e}")
                log.warning("[%s] detail call failed for %r: %s", j.company, j.title, e)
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


# ------------------------------------------------------------------ commands
def cmd_companies(a):
    C.build(make_session(a.delay), a.top, probe=not a.no_probe, workers=a.workers)


def _rows_or_exit():
    rows = C.load_csv()
    if not rows:
        sys.exit("companies_ats.csv not found - run: python main.py companies")
    return rows


def cmd_verify(a):
    C.verify(make_session(a.delay), _rows_or_exit(), workers=a.workers)


def cmd_detect(a):
    detect.run(make_session(a.delay), _rows_or_exit(), workers=a.workers,
               probe_workday=a.probe_workday, limit=a.limit)


def cmd_coverage(a):
    report_coverage(_rows_or_exit(), OUT, a.include_low_confidence)


def cmd_scrape(a):
    rows = _rows_or_exit()
    if a.company:
        rows = [r for r in rows if a.company.lower() in r["company"].lower()]
    if a.limit:
        rows = rows[:a.limit]
    if a.max_pages:
        Workday.MAX_PAGES = a.max_pages
    max_years = None if a.any_experience else a.max_years
    api_rows, custom_rows, skipped = plan_rows(rows, a.include_low_confidence)
    print(f"Scraping {len(api_rows)} API-based and {len(custom_rows)} browser-based careers sites "
          f"(window: {a.hours}h); {len(skipped)} row(s) skipped - run `python main.py coverage` for why")

    session = make_session(a.delay)
    ckpt = state.Checkpoint(OUT, a.hours, resume=a.resume)
    jobs, summary, errors, todo = [], [], [], []
    for r in api_rows:
        k = ckpt.key(r)
        if ckpt.has(k):
            got = ckpt.get(k)
            jobs += got
            print(f"  [resumed] {r['company']}: {len(got)} match(es)")
        else:
            todo.append(r)

    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(process, session, r, a.hours, max_years, not a.include_interns): r for r in todo}
        for i, f in enumerate(as_completed(futs), 1):
            r = futs[f]
            got, err = f.result()
            jobs += got
            if err:
                errors.append((r["company"], err))
            else:
                ckpt.put(ckpt.key(r), got)      # errored companies are retried by --resume
            summary.append({"company": r["company"], "platform": r["ats_platform"], "ats_id": r["ats_id"],
                            "matches": len(got), "error": err, **DIAG.summary(r["company"])})
            print(f"  [{i}/{len(todo)}] {r['company']}: {len(got)} match(es)" + (f"  ERROR {err}" if err else ""))

    if custom_rows and not a.no_browser:
        robots = None if a.ignore_robots else Robots(session)
        raw = scrape_custom(custom_rows, headless=not a.show_browser, robots=robots)
        now = datetime.now(timezone.utc)
        raw = [j for j in raw if is_entry_level(j.title) and in_window(j.posted, j.date_only, a.hours, now)
               and location_ok(j.location) and not (not a.include_interns and is_intern(j.title))]
        for j in raw:
            j.extra["keyword"] = match_keyword(j.title)
        jobs += raw
        print(f"  [browser] {len(raw)} match(es)")

    uniq = {}
    for j in jobs:
        uniq.setdefault(dedupe.job_key(j), j)
    jobs = list(uniq.values())

    seen = None if a.no_history else ({} if a.reset_history else dedupe.load_seen(OUT))
    shown, repeats = jobs, 0
    if seen is not None and not a.include_seen:
        shown, rep = dedupe.split_seen(jobs, seen)
        repeats = len(rep)
    shown = dedupe.merge_locations(shown)

    now = datetime.now()
    records = [to_record(j, now) for j in shown]
    paths = write_report(records, OUT, a.hours)
    if seen is not None:
        dedupe.save_seen(OUT, seen, jobs)       # only after the report was written successfully

    with open(os.path.join(OUT, "last_run.json"), "w", encoding="utf-8") as f:
        json.dump({"finished": datetime.now().isoformat(timespec="seconds"), "hours": a.hours,
                   "companies": sorted(summary, key=lambda c: c["company"])}, f, indent=1)

    print(f"\n{len(records)} entry-level cyber job(s) -> {paths['html']}")
    if repeats:
        print(f"{repeats} posting(s) already reported in earlier runs were hidden (--include-seen to show them)")
    http_bad = sum(1 for c in summary if c["http_failure_count"])
    enr_bad = sum(c["enrich_failure_count"] for c in summary)
    if errors or http_bad or enr_bad:
        print(f"{len(errors)} company error(s), {http_bad} company(ies) with failed requests, "
              f"{enr_bad} failed detail call(s). Details: output/scrape.log, `python main.py coverage`; "
              f"`python main.py verify` re-checks platform entries; `--resume` retries errored companies.")


def _setup_logging(verbose):
    os.makedirs(OUT, exist_ok=True)
    log.setLevel(logging.INFO)
    fh = logging.FileHandler(os.path.join(OUT, "scrape.log"), encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    ch = logging.StreamHandler()
    ch.setLevel(logging.WARNING if verbose else logging.CRITICAL)
    log.addHandler(fh)
    log.addHandler(ch)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-v", "--verbose", action="store_true", help="also print warnings to the console")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--workers", type=int, default=8)
        sp.add_argument("--delay", type=float, default=0.2,
                        help="minimum seconds between requests to the same host (default 0.2)")

    c = sub.add_parser("companies")
    c.add_argument("--top", type=int, default=500)
    c.add_argument("--no-probe", action="store_true", help="seed list only, skip ATS auto-detection")
    common(c)
    c.set_defaults(fn=cmd_companies)

    v = sub.add_parser("verify")
    common(v)
    v.set_defaults(fn=cmd_verify)

    d = sub.add_parser("detect", help="find the ATS for unknown/unsupported rows from careers pages")
    d.add_argument("--limit", type=int)
    d.add_argument("--probe-workday", action="store_true",
                   help="also try guessing <name>.wdN.myworkdayjobs.com tenants (slow)")
    common(d)
    d.set_defaults(fn=cmd_detect)

    cv = sub.add_parser("coverage", help="what is scraped/skipped, and errors from the last run")
    cv.add_argument("--include-low-confidence", action="store_true")
    cv.set_defaults(fn=cmd_coverage)

    s = sub.add_parser("scrape")
    s.add_argument("--hours", type=int, default=24)
    s.add_argument("--company", help="only companies whose name contains this text")
    s.add_argument("--limit", type=int, help="only the first N companies (by rank)")
    s.add_argument("--max-years", type=int, default=DEFAULT_MAX_YEARS,
                   help=f"drop jobs whose description requires more than N years (default {DEFAULT_MAX_YEARS})")
    s.add_argument("--any-experience", action="store_true", help="turn the --max-years check off")
    s.add_argument("--include-interns", action="store_true", help="keep intern / co-op titles")
    s.add_argument("--max-pages", type=int, help="Workday result pages per search term (default 10)")
    s.add_argument("--resume", action="store_true", help="reuse today's finished companies from the checkpoint")
    s.add_argument("--include-seen", action="store_true", help="show postings reported in earlier runs too")
    s.add_argument("--no-history", action="store_true", help="don't read or write the seen-postings history")
    s.add_argument("--reset-history", action="store_true", help="forget previously seen postings first")
    s.add_argument("--include-low-confidence", action="store_true")
    s.add_argument("--no-browser", action="store_true", help="skip Playwright (custom) sites")
    s.add_argument("--show-browser", action="store_true", help="run Chromium with a visible window")
    s.add_argument("--ignore-robots", action="store_true", help="don't honour robots.txt for browser sites")
    common(s)
    s.set_defaults(fn=cmd_scrape)
    return p


def main():
    a = build_parser().parse_args()
    _setup_logging(a.verbose)
    a.fn(a)


if __name__ == "__main__":
    main()
