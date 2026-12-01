"""
Best-effort Playwright scraper for custom career sites (Apple, Google, Meta, ...).
Generic on purpose: collects links whose text looks like a cyber/IT title and guesses location
and date from the surrounding card text. Dates are often unavailable -> reported as 'date unknown'.
Pages disallowed by robots.txt are skipped when a `robots` checker is passed.
"""
from __future__ import annotations

import re

from adapters import Job
from filters import SEARCH_QUERIES, match_keyword, parse_relative

_JS = """() => [...document.querySelectorAll('a[href]')].map(a => {
  const card = a.closest('li,tr,article,[class*=job],[class*=card],[class*=result]') || a.parentElement;
  return {href: a.href, text: (a.innerText || '').trim(), ctx: (card ? card.innerText : '').trim()};
})"""
_LOC_HINT = re.compile(r"(remote|,\s*[A-Z]{2}\b|united states|usa)", re.I)


def scrape_custom(rows, log=print, headless=True, queries=None, robots=None):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        log("Playwright not installed; skipping custom sites (pip install playwright && playwright install chromium)")
        return []
    queries = queries or SEARCH_QUERIES[:3]
    jobs, seen = [], set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                                             "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
        for row in rows:
            tmpl = row["careers_url"]
            urls = [tmpl.replace("{query}", q.replace(" ", "+")) for q in queries] if "{query}" in tmpl else [tmpl]
            for url in urls:
                if robots is not None and not robots.allowed(url):
                    log(f"  [browser] {row['company']}: skipped, disallowed by robots.txt "
                        f"(--ignore-robots to override): {url}")
                    continue
                page = ctx.new_page()
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(3500)
                    for _ in range(3):
                        page.mouse.wheel(0, 4000)
                        page.wait_for_timeout(700)
                    for a in page.evaluate(_JS):
                        title = a["text"].split("\n")[0].strip()
                        if not (8 <= len(title) <= 140) or not match_keyword(title):
                            continue
                        if a["href"] in seen:
                            continue
                        seen.add(a["href"])
                        lines = [l.strip() for l in a["ctx"].split("\n") if l.strip() and l.strip() != title]
                        loc = next((l for l in lines if _LOC_HINT.search(l) and len(l) < 90), "")
                        posted, date_only = parse_relative(a["ctx"])
                        jobs.append(Job(row["company"], title, loc, a["href"], posted, date_only,
                                        source="browser"))
                except Exception as e:  # one broken site must not stop the run
                    log(f"  [browser] {row['company']}: {type(e).__name__}")
                finally:
                    page.close()
        browser.close()
    return jobs
