import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import datetime, timedelta, timezone
from filters import *

KEEP = ["SOC Analyst", "Penetration Tester", "Cyber Security Engineer", "Security Analyst I",
        "Information Security Analyst", "GRC Analyst", "Technology Risk Analyst", "Network Analyst",
        "IT Support Specialist", "Systems Engineer", "Vulnerability Management Analyst",
        "Cybersecurity Analyst", "SOC Analyst - Tier 1", "Identity and Access Management Analyst",
        "Threat Intelligence Analyst", "Application Security Engineer"]
DROP_LEVEL = ["Senior Security Engineer", "Sr. SOC Analyst", "Staff Security Engineer", "Principal Pentester",
              "Security Team Lead", "Security Manager", "Director, Cybersecurity", "Security Architect",
              "Security Engineer II", "Security Engineer III", "Cyber Analyst IV", "Security Engineer Level 2",
              "Security Analyst Grade 3", "SOC Analyst - Tier 2", "Security Engineer L4", "Security Analyst 2"]
DROP_TOPIC = ["Security Guard", "Loss Prevention Officer", "Credit Risk Analyst", "Account Executive, Security",
              "Registered Nurse", "Securities Trader", "Physical Security Specialist"]

fails = []
for t in KEEP:
    if not (match_keyword(t) and is_entry_level(t)): fails.append(("keep", t))
for t in DROP_LEVEL:
    if match_keyword(t) and is_entry_level(t): fails.append(("level", t))
for t in DROP_TOPIC:
    if match_keyword(t): fails.append(("topic", t))

for loc, exp in [("New York, NY", True), ("Remote - Germany", True), ("Bangalore, IN", False),
                 ("Austin, Texas", True), ("London, United Kingdom", False), ("", True),
                 ("US-CA-San Jose", True), ("Seattle", True), ("Toronto, Canada", False),
                 ("Reston, VA, United States", True)]:
    if location_ok(loc) != exp: fails.append(("loc", loc))

for txt, exp in [("Pay range $85,000 - $120,000 per year", "$85,000 - $120,000"),
                 ("salary $60k to $80k", "$60k to $80k"), ("no pay info", ""),
                 ("&lt;p&gt;Base: $24.50 - $31.00/hour&lt;/p&gt;", "$24.50 - $31.00/hour")]:
    got = find_salary(txt)
    if got != exp: fails.append(("salary", txt, got))

now = datetime.now(timezone.utc)
assert in_window(now - timedelta(hours=5), False, 24)
assert not in_window(now - timedelta(hours=30), False, 24)
assert in_window(now - timedelta(days=1), True, 24)
assert not in_window(now - timedelta(days=2), True, 24)
assert in_window(None, False, 24)
assert parse_relative("Posted Today")[0] is not None
assert parse_relative("Posted 30+ Days Ago")[0].date() < now.date() - timedelta(days=20)
assert parse_iso("2026-11-25T09:31:18-05:00") is not None
print("FAILS:", fails if fails else "none")
