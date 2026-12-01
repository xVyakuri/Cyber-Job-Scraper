"""Offline end-to-end test with canned API responses (no network)."""
import os, sys, tempfile, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import datetime, timedelta, timezone
import requests
import main, report, companies as C
from diagnostics import DIAG

now = datetime.now(timezone.utc)
iso = lambda h: (now - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
today = now.strftime("%Y-%m-%d")

class Resp:
    def __init__(s, data, code=200): s._d, s.status_code, s.text = data, code, json.dumps(data)
    def json(s): return s._d

WD_DETAIL = {
    "1": {"startDate": today, "location": "Reston, VA", "jobDescription": "Salary $65,000 to $85,000",
          "externalUrl": "https://wd/ext1"},
    # list page said "2 Locations": the detail call must supply the real places (US -> kept)
    "4": {"startDate": today, "location": "Austin, TX", "additionalLocations": ["Remote"],
          "jobDescription": "Entry level"},
    # "2 Locations" that are both abroad -> dropped once the real places are known
    "5": {"startDate": today, "location": "Berlin, Germany", "additionalLocations": ["Munich, Germany"],
          "jobDescription": "Entry level"},
}

class FakeSession:
    def get(self, url, **kw):
        if "boards-api.greenhouse.io/v1/boards/acme/jobs/" in url:
            return Resp({"content": "&lt;p&gt;Pay: $70,000 - $90,000&lt;/p&gt;", "pay_input_ranges": []})
        if "boards-api.greenhouse.io/v1/boards/acme/jobs" in url:
            J = lambda i, t, loc, h: {"id": i, "title": t, "location": {"name": loc}, "absolute_url": f"https://x/{i}",
                                      "first_published": iso(h)}
            return Resp({"jobs": [J(1, "SOC Analyst", "New York, NY", 3), J(2, "Senior Security Engineer", "NY", 2),
                                  J(3, "Security Analyst II", "Austin, TX", 2), J(4, "Penetration Tester", "Berlin, Germany", 2),
                                  J(5, "Cybersecurity Analyst", "Remote - Brazil", 5), J(6, "SOC Analyst", "Denver, CO", 60),
                                  J(7, "Security Guard", "Boston, MA", 1), J(8, "Security Analyst Intern", "Boston, MA", 1)]})
        if "myworkdayjobs.com/wday/cxs/wd/site/job/" in url:
            return Resp({"jobPostingInfo": WD_DETAIL[url.rsplit("/", 1)[1]]})
        if "api.lever.co" in url:
            return Resp([{"text": "IT Support Specialist", "categories": {"location": "Remote"},
                          "createdAt": int((now - timedelta(hours=1)).timestamp() * 1000),
                          "hostedUrl": "https://lever/1", "salaryRange": {"min": 60000, "max": 75000, "currency": "USD"}}])
        return Resp({}, 404)
    def post(self, url, **kw):
        if kw["json"]["offset"] > 0 or kw["json"]["searchText"] != "security":
            return Resp({"jobPostings": []})
        P = lambda p, loc, posted, t="Information Security Analyst": {"title": t, "externalPath": p,
                                                                      "locationsText": loc, "postedOn": posted}
        return Resp({"jobPostings": [
            P("/job/1", "Reston, VA", "Posted Today"),
            P("/job/2", "Reston, VA", "Posted 30+ Days Ago"),
            P("/job/3", "Reston, VA", "Posted Today", "Security Engineer III"),
            P("/job/4", "2 Locations", "Posted Today", "Security Analyst"),
            P("/job/5", "2 Locations", "Posted Today", "Security Analyst")]})

s = FakeSession()
gh, err = main.process(s, {"company": "Acme", "ats_platform": "greenhouse", "ats_id": "acme"}, 24, None)
titles = sorted((j.title, j.location) for j in gh)
print("greenhouse:", titles)
assert err is None
assert titles == [("Cybersecurity Analyst", "Remote - Brazil"), ("SOC Analyst", "New York, NY")], titles
assert [j for j in gh if j.title == "SOC Analyst"][0].salary == "$70,000 - $90,000"
gh_i, _ = main.process(s, {"company": "Acme", "ats_platform": "greenhouse", "ats_id": "acme"}, 24, None,
                       exclude_interns=False)
assert any(j.title == "Security Analyst Intern" for j in gh_i)

wd, err = main.process(s, {"company": "WD Co", "ats_platform": "workday", "ats_id": "wd|wd1|site"}, 24, None)
print("workday:", [(j.title, j.location, j.salary) for j in wd])
assert err is None and len(wd) == 2, wd
by_title = {j.title: j for j in wd}
assert by_title["Information Security Analyst"].salary == "$65,000 to $85,000"
assert by_title["Security Analyst"].location == "Austin, TX; Remote"   # "2 Locations" resolved + kept

lv, _ = main.process(s, {"company": "Lev", "ats_platform": "lever", "ats_id": "lev"}, 24, None)
assert len(lv) == 1 and lv[0].salary == "$60,000 - $75,000"

# ---- failures must be loud, not "0 matches"
class Fail500:
    def get(self, url, **kw): return Resp({}, 500)
    def post(self, url, **kw): return Resp({}, 503)
class Boom:
    def get(self, url, **kw): raise requests.ConnectionError("dns")
    def post(self, url, **kw): raise requests.ConnectionError("dns")
class BadJson:
    class R:
        status_code, text = 200, "<html>blocked</html>"
        def json(self): raise ValueError("no json")
    def get(self, url, **kw): return self.R()
for sess, plat, aid in [(Fail500(), "greenhouse", "x"), (Fail500(), "workday", "t|wd1|s"),
                        (Boom(), "lever", "x"), (BadJson(), "ashby", "x")]:
    jobs_, e = main.process(sess, {"company": f"F-{plat}", "ats_platform": plat, "ats_id": aid}, 24, None)
    assert jobs_ == [] and e and "FetchError" in e, (plat, e)
    assert DIAG.summary(f"F-{plat}")["http_failure_count"] >= 1
print("failures reported:", e)

# ---- failed detail call: job kept, failure counted
class NoDetail(FakeSession):
    def get(self, url, **kw):
        if "/jobs/1" in url and "greenhouse" in url: return Resp({}, 500)
        return super().get(url, **kw)
g2, _ = main.process(NoDetail(), {"company": "Acme2", "ats_platform": "greenhouse", "ats_id": "acme"}, 24, None)
assert any(j.extra.get("enrich_failed") for j in g2)
assert DIAG.summary("Acme2")["enrich_failure_count"] == 1

recs = [report.to_record(j, now) for j in gh + wd + lv]
with tempfile.TemporaryDirectory() as d:
    paths = report.write_report(recs, d, 24)
    html = open(paths["html"]).read()
    assert "SOC Analyst" in html and "</script>" in html
    print("report ok:", {k: os.path.basename(v) for k, v in paths.items()})

# companies.csv roundtrip + classify without network
rows = [{"rank": 1, "company": "NVIDIA", "ticker": "NVDA", "country": "US", "market_cap_usd": "1"}]
r = C.classify(s, rows[0], probe=False)
assert r["ats_platform"] == "workday"
r2 = C.classify(s, {"rank": 2, "company": "Zzz Corp", "ticker": "ZZZ", "country": "", "market_cap_usd": ""}, probe=False)
assert r2["ats_platform"] == "unknown"
print("ALL PIPELINE TESTS PASSED")
