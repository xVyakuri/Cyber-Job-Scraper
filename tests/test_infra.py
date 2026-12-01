"""Offline tests: dedupe/history, checkpoint, planning, robots, detect, polite session."""
import os, sys, json, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import datetime, timedelta, timezone
import dedupe, state, detect
from adapters import Job, PoliteSession
from planning import plan_rows, report_coverage
from robots import Robots

now = datetime.now(timezone.utc)
mk = lambda c, t, loc, url, h=1, sal="": Job(c, t, loc, url, now - timedelta(hours=h), False, sal)

# --- merge: same posting at several locations -> one row
jobs = [mk("A", "SOC Analyst", "Austin, TX", "u1"), mk("A", "SOC Analyst", "Denver, CO", "u2", sal="$1"),
        mk("A", "SOC Analyst", "Boston, MA", "u3"), mk("A", "SOC Analyst", "Reston, VA", "u4"),
        mk("B", "SOC Analyst", "NYC", "u5")]
m = dedupe.merge_locations(jobs)
assert len(m) == 2
a = [j for j in m if j.company == "A"][0]
assert a.location == "Austin, TX; Denver, CO; Boston, MA (+1 more)" and a.salary == "$1", a.location

# --- history: seen jobs hidden next run, pruned after 14 days
with tempfile.TemporaryDirectory() as d:
    seen = dedupe.load_seen(d); assert seen == {}
    fresh, rep = dedupe.split_seen(jobs, seen); assert len(fresh) == 5
    dedupe.save_seen(d, seen, jobs)
    seen2 = dedupe.load_seen(d)
    fresh, rep = dedupe.split_seen(jobs + [mk("C", "Cyber Analyst", "NYC", "u9")], seen2)
    assert [j.url for j in fresh] == ["u9"] and len(rep) == 5
    assert dedupe.load_seen(d, now + timedelta(days=15)) == {}
    dedupe.reset_seen(d); assert dedupe.load_seen(d) == {}

# --- checkpoint roundtrip + only same-day/same-window resumes
with tempfile.TemporaryDirectory() as d:
    c = state.Checkpoint(d, 24)
    c.put("greenhouse|a", [mk("A", "SOC Analyst", "Austin, TX", "u1")])
    c2 = state.Checkpoint(d, 24, resume=True)
    got = c2.get("greenhouse|a")
    assert got[0].title == "SOC Analyst" and got[0].posted is not None
    assert not state.Checkpoint(d, 48, resume=True).has("greenhouse|a")

# --- planning: every row accounted for, unsupported platform + url -> browser
R = lambda rank, co, plat, aid="", url="", conf="seed", st="ok": {
    "rank": rank, "company": co, "ticker": "", "country": "", "market_cap_usd": "", "ats_platform": plat,
    "ats_id": aid, "careers_url": url, "confidence": conf, "status": st, "notes": ""}
rows = [R(1, "A", "workday", "a|wd1|s"), R(2, "A2", "workday", "a|wd1|s"), R(3, "B", "unknown", conf="none"),
        R(4, "C", "greenhouse", "c", conf="low"), R(5, "D", "lever", "d", st="failed"),
        R(6, "E", "icims", url="https://careers-e.icims.com"), R(7, "F", "icims"), R(8, "G", "custom"),
        R(9, "H", "greenhouse", "")]
api, br, sk = plan_rows(rows)
assert [r["company"] for r in api] == ["A"] and [r["company"] for r in br] == ["E"]
assert sorted(c for _, c in sk) == sorted(["duplicate", "unknown", "low_confidence", "failed", "no_url", "no_url", "missing_id"])
assert len(plan_rows(rows, include_low=True)[0]) == 2
assert len(api) + len(br) + len(sk) == len(rows)
with tempfile.TemporaryDirectory() as d:
    lines = []; report_coverage(rows, d, log=lines.append); assert "skipped: 7" in lines[0]

# --- robots
class RS:
    def get(self, url, **kw):
        class R_: pass
        r = R_()
        if "blocked.com" in url: r.status_code, r.text = 200, "User-agent: *\nDisallow: /search"
        elif "down.com" in url: r.status_code, r.text = 503, ""
        else: r.status_code, r.text = 404, ""
        return r
rb = Robots(RS())
assert not rb.allowed("https://blocked.com/search?q=x") and rb.allowed("https://blocked.com/about")
assert not rb.allowed("https://down.com/jobs") and rb.allowed("https://nofile.com/jobs")

# --- detect: fingerprints
FP = [("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite/job/x", "workday", "nvidia|wd5|NVIDIAExternalCareerSite"),
      ("https://acme.wd1.myworkdayjobs.com/External", "workday", "acme|wd1|External"),
      ('<a href="https://boards.greenhouse.io/acmeco/jobs/1">', "greenhouse", "acmeco"),
      ("https://job-boards.greenhouse.io/embed/job_board?for=acmeco", "greenhouse", "acmeco"),
      ("https://jobs.lever.co/acme", "lever", "acme"), ("https://jobs.ashbyhq.com/acme", "ashby", "acme"),
      ("https://careers.smartrecruiters.com/Acme", "smartrecruiters", "Acme"),
      ("https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/jobs", "oracle", "jpmc.fa.oraclecloud.com|CX_1001"),
      ("https://careers-acme.icims.com/jobs/search", "icims", ""), ("no ats here", None, None)]
for text, plat, aid in FP:
    got = detect.fingerprint(text)
    assert (got[0], got[1]) == (plat, aid) if plat else got is None, (text, got)

class DS:
    class R_:
        def __init__(s, url, text, code=200): s.url, s.text, s.status_code = url, text, code
    def get(self, url, **kw):
        if url == "https://careers.zzz.com":
            return self.R_("https://zzz.wd1.myworkdayjobs.com/en-US/ZzzCareers",
                           "<html>Zzz careers</html>")
        if url == "https://jobs.yyy.com":
            return self.R_(url, '<html>Yyy careers <a href="https://yyy.eightfold.ai/careers">go</a></html>')
        return self.R_(url, "", 404)
row = {"company": "Zzz Corp", "ticker": "ZZZ", "careers_url": "", "ats_platform": "unknown", "confidence": "none"}
u = detect.detect_row(DS(), row)
assert (u["ats_platform"], u["ats_id"], u["confidence"]) == ("workday", "zzz|wd1|ZzzCareers", "detected"), u
u = detect.detect_row(DS(), {"company": "Yyy Inc", "ticker": "YYY", "careers_url": "", "ats_platform": "unknown", "confidence": "none"})
assert u["ats_platform"] == "eightfold" and u["careers_url"] == "https://jobs.yyy.com"
assert detect.detect_row(DS(), {"company": "Nope", "ticker": "NOPE", "careers_url": "", "ats_platform": "unknown", "confidence": "none"}) is None

# --- polite session spaces requests to the same host
ps = PoliteSession(0.15)
ps.request = PoliteSession.request.__get__(ps)       # real method; stub the network layer:
import requests
requests.Session.request = lambda self, method, url, *a, **k: None
t0 = time.monotonic()
for _ in range(4): ps.get("https://h.example/x")
assert time.monotonic() - t0 >= 0.40, "requests to one host should be spaced"
print("ALL INFRA TESTS PASSED")
