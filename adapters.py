"""
Specified adapter for each ATS depending on:
    fetch(session, company, ats_id) -> list[Job]   (light listing, no filtering)
     enrich(session, job)                            (optional: detail call for salary/date)
Do note that only public and unauthenticated JSON endpoints are used here.

Failure policy: the first listing request of every fetch() is *strict* - a non-200 response, a
network error or invalid JSON raises FetchError, so `process()` reports the company as errored
instead of silently returning "0 matches". Later pages are best-effort (logged + counted in
diagnostics). enrich() calls are strict too; the caller counts and logs the failures.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from diagnostics import DIAG
from filters import (SEARCH_QUERIES, is_placeholder_location, parse_iso, parse_relative)

log = logging.getLogger("jobscraper")

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
TIMEOUT = 25


class FetchError(RuntimeError):
    """A request that must succeed (first listing page, detail call) did not."""


# Basic Job class to hold information that would appear on all adapters.
@dataclass
class Job:
    company: str
    title: str
    location: str = ""
    url: str = ""
    posted: object = None          # aware datetime or None
    date_only: bool = False        # True when the source only gives a calendar day
    salary: str = ""
    source: str = ""
    description: str = ""
    extra: dict = field(default_factory=dict)


class PoliteSession(requests.Session):
    """requests.Session that spaces requests to the same host by at least `min_interval` seconds
    (thread-safe), so a parallel scrape doesn't hammer one ATS tenant."""

    def __init__(self, min_interval=0.2):
        super().__init__()
        self.min_interval = min_interval
        self._lock = threading.Lock()
        self._next = {}

    def request(self, method, url, *a, **kw):
        if self.min_interval > 0:
            host = urlparse(url).netloc
            with self._lock:
                now = time.monotonic()
                slot = max(now, self._next.get(host, 0.0))
                self._next[host] = slot + self.min_interval
            if slot > now:
                time.sleep(slot - now)
        return super().request(method, url, *a, **kw)


def make_session(delay: float = 0.2) -> requests.Session:
    s = PoliteSession(delay)
    s.headers.update({"User-Agent": UA, "Accept": "application/json, text/plain, */*"})
    # raise_on_status=False: after the retries are used up we still get the response back,
    # so the real status code (429/503...) gets logged instead of a generic RetryError.
    retry = Retry(total=3, backoff_factor=1.0, status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=None, respect_retry_after_header=True, raise_on_status=False)
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=16))
    return s


def _fail(url, what, strict, quiet):
    if quiet and not strict:
        return
    DIAG.http_failure(url, what)
    log.warning("[%s] %s %s", DIAG.current(), what, url[:160])
    if strict:
        raise FetchError(f"{what} {url[:120]}")


def _get_json(session, url, strict=False, quiet=False, **kw):
    """GET -> parsed JSON, or None on failure. Failures are logged and counted unless `quiet`
    (probes that expect misses). strict=True raises FetchError instead of returning None."""
    try:
        r = session.get(url, timeout=TIMEOUT, **kw)
    except requests.RequestException as e:
        _fail(url, type(e).__name__, strict, quiet)
        return None
    if r.status_code != 200:
        _fail(url, f"HTTP {r.status_code}", strict, quiet)
        return None
    try:
        return r.json()
    except ValueError:
        _fail(url, "invalid JSON", strict, quiet)
        return None


def _post_json(session, url, strict=False, quiet=False, **kw):
    try:
        r = session.post(url, timeout=TIMEOUT, **kw)
    except requests.RequestException as e:
        _fail(url, type(e).__name__, strict, quiet)
        return None
    if r.status_code != 200:
        _fail(url, f"HTTP {r.status_code}", strict, quiet)
        return None
    try:
        return r.json()
    except ValueError:
        _fail(url, "invalid JSON", strict, quiet)
        return None


# Greenhouse class
class Greenhouse:
    name = "greenhouse"

    @staticmethod
    def probe(session, slug, company_name=""):
        d = _get_json(session, f"https://boards-api.greenhouse.io/v1/boards/{slug}", quiet=True)
        return d.get("name", "") if isinstance(d, dict) else None

    @staticmethod
    def fetch(session, company, slug):
        d = _get_json(session, f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", strict=True)
        out = []
        for j in (d or {}).get("jobs", []):
            first = j.get("first_published")
            posted = parse_iso(first or j.get("updated_at"))
            # updated_at can reflect re-postings/edits: keep the job but label the date.
            extra = {"slug": slug, "id": j.get("id"), "date_fallback": not first}
            out.append(Job(company, j.get("title", ""), (j.get("location") or {}).get("name", ""),
                           j.get("absolute_url", ""), posted, False, source="greenhouse", extra=extra))
        return out

    @staticmethod
    def enrich(session, job):
        d = _get_json(session, f"https://boards-api.greenhouse.io/v1/boards/{job.extra['slug']}"
                               f"/jobs/{job.extra['id']}", strict=True, params={"pay_transparency": "true"})
        job.description = d.get("content", "")
        ranges = d.get("pay_input_ranges") or []
        if ranges:
            parts = []
            for r in ranges[:2]:
                lo, hi = r.get("min_cents"), r.get("max_cents")
                cur = {"USD": "$"}.get(r.get("currency_type", "USD"), r.get("currency_type", "") + " ")
                if lo is not None and hi is not None:
                    parts.append(f"{cur}{lo // 100:,} - {cur}{hi // 100:,}")
            job.salary = " / ".join(parts)


# Lever class
class Lever:
    name = "lever"

    @staticmethod
    def probe(session, slug, company_name=""):
        d = _get_json(session, f"https://api.lever.co/v0/postings/{slug}",
                      quiet=True, params={"mode": "json", "limit": 1})
        return "" if isinstance(d, list) and d else None

    @staticmethod
    def fetch(session, company, slug):
        d = _get_json(session, f"https://api.lever.co/v0/postings/{slug}", strict=True,
                      params={"mode": "json"})
        out = []
        for j in (d if isinstance(d, list) else []):
            cats = j.get("categories") or {}
            loc = ", ".join(cats.get("allLocations") or ([cats["location"]] if cats.get("location") else []))
            if j.get("workplaceType") == "remote" and "remote" not in loc.lower():
                loc = (loc + " (Remote)").strip()
            created = j.get("createdAt")
            posted = datetime.fromtimestamp(created / 1000, tz=timezone.utc) if created else None
            sal = ""
            sr = j.get("salaryRange")
            if sr and sr.get("min") and sr.get("max"):
                sal = f"${int(sr['min']):,} - ${int(sr['max']):,}" if sr.get("currency", "USD") == "USD" \
                    else f"{sr.get('currency')} {int(sr['min']):,} - {int(sr['max']):,}"
            out.append(Job(company, j.get("text", ""), loc, j.get("hostedUrl", ""), posted, False, sal,
                           "lever", j.get("descriptionPlain", "")))
        return out


# Ashby class
class Ashby:
    name = "ashby"

    @staticmethod
    def probe(session, slug, company_name=""):
        d = _get_json(session, f"https://api.ashbyhq.com/posting-api/job-board/{slug}", quiet=True)
        return "" if isinstance(d, dict) and d.get("jobs") else None

    @staticmethod
    def fetch(session, company, slug):
        d = _get_json(session, f"https://api.ashbyhq.com/posting-api/job-board/{slug}", strict=True,
                      params={"includeCompensation": "true"}) or {}
        out = []
        for j in d.get("jobs", []):
            loc = j.get("location", "") or ""
            if j.get("isRemote") and "remote" not in loc.lower():
                loc = (loc + " (Remote)").strip()
            comp = (j.get("compensation") or {}).get("compensationTierSummary", "")
            out.append(Job(company, j.get("title", ""), loc, j.get("jobUrl", ""),
                           parse_iso(j.get("publishedAt")), False, comp, "ashby",
                           j.get("descriptionPlain", "")))
        return out


# SmartRecruiters class
class SmartRecruiters:
    name = "smartrecruiters"

    @staticmethod
    def probe(session, slug, company_name=""):
        d = _get_json(session, f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                      quiet=True, params={"limit": 1})
        if isinstance(d, dict) and d.get("totalFound", 0) > 0:
            return ((d["content"][0].get("company") or {}).get("name")) or ""
        return None

    @staticmethod
    def fetch(session, company, slug):
        seen, out, first = set(), [], True
        for q in SEARCH_QUERIES:
            offset = 0
            while offset < 300:
                d = _get_json(session, f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                              strict=first, params={"q": q, "limit": 100, "offset": offset})
                first = False
                items = (d or {}).get("content", [])
                for j in items:
                    if j["id"] in seen:
                        continue
                    seen.add(j["id"])
                    loc = j.get("location") or {}
                    text = ", ".join(x for x in (loc.get("city"), loc.get("region"),
                                                 (loc.get("country") or "").upper()) if x)
                    if loc.get("remote"):
                        text += " (Remote)"
                    out.append(Job(company, j.get("name", ""), text,
                                   f"https://jobs.smartrecruiters.com/{slug}/{j['id']}",
                                   parse_iso(j.get("releasedDate")), False, source="smartrecruiters",
                                   extra={"slug": slug, "id": j["id"]}))
                if len(items) < 100:
                    break
                offset += 100
        return out

    @staticmethod
    def enrich(session, job):
        d = _get_json(session, f"https://api.smartrecruiters.com/v1/companies/{job.extra['slug']}"
                               f"/postings/{job.extra['id']}", strict=True)
        secs = ((d.get("jobAd") or {}).get("sections") or {})
        job.description = " ".join((v or {}).get("text", "") for v in secs.values())


# Workday class
class Workday:
    """ats_id = 'tenant|wdN|site'. Public CXS endpoints; date is a relative string in the list
    ('Posted Today'), exact startDate comes from the detail call. Multi-location jobs show up in
    the list as '2 Locations'; enrich() replaces that with the real place names."""
    name = "workday"
    MAX_PAGES = 10  # 20 results/page per search term (override with `scrape --max-pages`)

    @staticmethod
    def _base(ats_id):
        tenant, wd, site = ats_id.split("|")
        return tenant, site, f"https://{tenant}.{wd}.myworkdayjobs.com"

    @classmethod
    def probe(cls, session, ats_id, company_name=""):
        tenant, site, base = cls._base(ats_id)
        try:
            r = session.post(f"{base}/wday/cxs/{tenant}/{site}/jobs", timeout=TIMEOUT,
                             json={"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": "security"})
        except requests.RequestException:
            return None
        return "" if r.status_code == 200 and "jobPostings" in r.text else None

    @classmethod
    def fetch(cls, session, company, ats_id):
        tenant, site, base = cls._base(ats_id)
        url = f"{base}/wday/cxs/{tenant}/{site}/jobs"
        seen, out, first = set(), [], True
        for q in SEARCH_QUERIES:
            for page in range(cls.MAX_PAGES):
                d = _post_json(session, url, strict=first, json={
                    "appliedFacets": {}, "limit": 20, "offset": page * 20, "searchText": q})
                first = False
                if d is None:
                    break
                postings = d.get("jobPostings", [])
                for p in postings:
                    path = p.get("externalPath")
                    if not path or path in seen:
                        continue
                    seen.add(path)
                    posted, _ = parse_relative(p.get("postedOn", ""))
                    out.append(Job(company, p.get("title", ""), p.get("locationsText", ""),
                                   f"{base}/{site}{path}", posted, True, source="workday",
                                   extra={"tenant": tenant, "site": site, "base": base, "path": path,
                                          "posted_text": p.get("postedOn", "")}))
                if len(postings) < 20:
                    break
        return out

    @staticmethod
    def enrich(session, job):
        e = job.extra
        d = _get_json(session, f"{e['base']}/wday/cxs/{e['tenant']}/{e['site']}{e['path']}", strict=True)
        info = (d or {}).get("jobPostingInfo") or {}
        if info.get("startDate"):
            job.posted, job.date_only = parse_iso(info["startDate"]), True
        job.description = info.get("jobDescription", "")
        places = []
        for p in [info.get("location")] + list(info.get("additionalLocations") or []):
            if p and p not in places:
                places.append(p)
        if places and (not job.location or is_placeholder_location(job.location)):
            job.location = "; ".join(places)
            country = (info.get("country") or {}).get("descriptor", "")
            if country and country.lower() not in job.location.lower():
                job.location += f", {country}"
        if info.get("externalUrl"):
            job.url = info["externalUrl"]


# Oracle HCM class
class OracleHCM:
    """ats_id = 'host|siteNumber' e.g. 'jpmc.fa.oraclecloud.com|CX_1001'. Sorted newest first."""
    name = "oracle"

    @classmethod
    def probe(cls, session, ats_id, company_name=""):
        return "" if cls._page(session, ats_id, "security", 1, 0, quiet=True) is not None else None

    @staticmethod
    def _page(session, ats_id, kw, limit, offset, strict=False, quiet=False):
        host, site = ats_id.split("|")
        url = (f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
               f"?onlyData=true&expand=requisitionList.secondaryLocations"
               f"&finder=findReqs;siteNumber={site},keyword={kw},limit={limit},offset={offset},"
               f"sortBy=POSTING_DATES_DESC")
        d = _get_json(session, url, strict=strict, quiet=quiet)
        if not d or not d.get("items"):
            return None
        return d["items"][0].get("requisitionList", [])

    @classmethod
    def fetch(cls, session, company, ats_id):
        host, site = ats_id.split("|")
        seen, out, first = set(), [], True
        for q in SEARCH_QUERIES[:5]:
            for page in range(8):
                items = cls._page(session, ats_id, q.replace(" ", "%20"), 25, page * 25, strict=first) or []
                first = False
                for j in items:
                    if j["Id"] in seen:
                        continue
                    seen.add(j["Id"])
                    posted, _ = parse_relative(j.get("PostedDate", ""))
                    out.append(Job(company, j.get("Title", ""), j.get("PrimaryLocation", ""),
                                   f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{j['Id']}",
                                   posted, True, source="oracle",
                                   extra={"host": host, "site": site, "id": j["Id"]}))
                if len(items) < 25:
                    break
        return out

    @staticmethod
    def enrich(session, job):
        e = job.extra
        d = _get_json(session, f"https://{e['host']}/hcmRestApi/resources/latest/"
                               f"recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
                               f"&finder=ById;Id=\"{e['id']}\",siteNumber={e['site']}", strict=True)
        items = (d or {}).get("items") or []
        if items:
            job.description = items[0].get("ExternalDescriptionStr", "")


# Amazon class
class Amazon:
    name = "amazon"

    @staticmethod
    def probe(session, ats_id, company_name=""):
        return ""

    @staticmethod
    def fetch(session, company, ats_id):
        seen, out, first = set(), [], True
        for q in SEARCH_QUERIES:
            for page in range(5):
                d = _get_json(session, "https://www.amazon.jobs/en/search.json", strict=first, params={
                    "base_query": q, "sort": "recent", "result_limit": 100, "offset": page * 100,
                    "country[]": "USA"}) or {}
                first = False
                jobs = d.get("jobs", [])
                for j in jobs:
                    if j["id"] in seen:
                        continue
                    seen.add(j["id"])
                    posted, _ = parse_relative(j.get("posted_date", ""))
                    out.append(Job(company, j.get("title", ""), j.get("normalized_location", ""),
                                   "https://www.amazon.jobs" + j.get("job_path", ""), posted, True,
                                   source="amazon",
                                   description=" ".join(j.get(k) or "" for k in (
                                       "description", "basic_qualifications", "preferred_qualifications"))))
                if len(jobs) < 100:
                    break
        return out


ADAPTERS = {c.name: c for c in (Greenhouse, Lever, Ashby, SmartRecruiters, Workday, OracleHCM, Amazon)}
