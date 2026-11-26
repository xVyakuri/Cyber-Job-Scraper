"""Offline end-to-end test with canned API responses (no network)."""
import os, sys, tempfile, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import datetime, timedelta, timezone
import main, report, companies as C

now = datetime.now(timezone.utc)
iso = lambda h: (now - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S+00:00")

class Resp:
    def __init__(s, data, code=200): s._d, s.status_code, s.text = data, code, json.dumps(data)
    def json(s): return s._d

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
                                  J(7, "Security Guard", "Boston, MA", 1)]})
        if "myworkdayjobs.com/wday/cxs/wd/site/job/1" in url:
            return Resp({"jobPostingInfo": {"startDate": now.strftime("%Y-%m-%d"), "location": "Reston, VA",
                                            "jobDescription": "Salary $65,000 to $85,000", "externalUrl": "https://wd/ext1"}})
        if "api.lever.co" in url:
            return Resp([{"text": "IT Support Specialist", "categories": {"location": "Remote"},
                          "createdAt": int((now - timedelta(hours=1)).timestamp() * 1000),
                          "hostedUrl": "https://lever/1", "salaryRange": {"min": 60000, "max": 75000, "currency": "USD"}}])
        return Resp({}, 404)
    def post(self, url, **kw):
        if kw["json"]["offset"] > 0 or kw["json"]["searchText"] != "security":
            return Resp({"jobPostings": []})
        return Resp({"jobPostings": [
            {"title": "Information Security Analyst", "externalPath": "/job/1", "locationsText": "Reston, VA", "postedOn": "Posted Today"},
            {"title": "Information Security Analyst", "externalPath": "/job/2", "locationsText": "Reston, VA", "postedOn": "Posted 30+ Days Ago"},
            {"title": "Security Engineer III", "externalPath": "/job/3", "locationsText": "Reston, VA", "postedOn": "Posted Today"}]})

s = FakeSession()
gh, _ = main.process(s, {"company": "Acme", "ats_platform": "greenhouse", "ats_id": "acme"}, 24, None)
titles = sorted((j.title, j.location) for j in gh)
print("greenhouse:", titles)
assert titles == [("Cybersecurity Analyst", "Remote - Brazil"), ("SOC Analyst", "New York, NY")], titles
assert [j for j in gh if j.title == "SOC Analyst"][0].salary == "$70,000 - $90,000"

wd, _ = main.process(s, {"company": "WD Co", "ats_platform": "workday", "ats_id": "wd|wd1|site"}, 24, None)
print("workday:", [(j.title, j.salary, j.posted.date()) for j in wd])
assert len(wd) == 1 and wd[0].salary == "$65,000 to $85,000"

lv, _ = main.process(s, {"company": "Lev", "ats_platform": "lever", "ats_id": "lev"}, 24, None)
assert len(lv) == 1 and lv[0].salary == "$60,000 - $75,000"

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
