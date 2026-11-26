"""
This script is used to define variables and functions to assist in matching titles, levels,
locations, salaries, and dates when querying ATS search boxes.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone

# Search terms sent to ATS search boxes (Workday, SmartRecruiters, Oracle, Amazon).
SEARCH_QUERIES = [
    "security", "cyber", "risk", "compliance", "network analyst",
    "systems engineer", "IT support",
]

# Key terms to match cybersecurity jobs.
_CYBER_TERMS = [
    r"cyber", r"security", r"infosec", r"pen[\s-]?test", r"penetration",
    r"red[\s-]team", r"blue[\s-]team", r"purple[\s-]team", r"vulnerab",
    r"threat", r"incident response", r"\bsiem\b", r"\bsoc\b", r"\biam\b",
    r"\bgrc\b", r"devsecops", r"appsec", r"forensic", r"malware", r"\bdfir\b",
    r"cryptograph", r"encryption", r"identity (?:and|&) access",
    r"network (?:analyst|engineer|administrator|technician|operations)",
    r"systems? (?:engineer|administrator|analyst)", r"information technology",
]
_CYBER_RE = re.compile("|".join(_CYBER_TERMS), re.I)
_IT_RE = re.compile(r"\bIT\b")  # case-sensitive so "it" never matches
_RISK_RE = re.compile(r"compliance|\brisk\b|governance|\baudit", re.I)
_RISK_QUALIFIER_RE = re.compile(
    r"cyber|security|information|technology|\bIT\b|cloud|privacy|\bdata\b|technical|\bgrc\b", re.I)
_STRONG_RE = re.compile(
    r"cyber|information|infosec|\bIT\b|network|application|cloud|product|software|"
    r"threat|vulnerab|incident|\bsoc\b|\biam\b|\bgrc\b|compliance", re.I)
_PHYSICAL_RE = re.compile(
    r"\b(security (?:guard|officer|supervisor|patrol)|guard|loss prevention|"
    r"facilit(?:y|ies) security|personnel security|armed|patrol|social security|"
    r"industrial security|physical security|protective|investigator)\b", re.I)
_NON_CYBER_RE = re.compile(
    r"\b(sales|account executive|marketing|recruit\w*|customer success|counsel|attorney|"
    r"paralegal|payroll|billing|nurse|pharmac\w+)\b", re.I)


def match_keyword(title: str):
    """Return the matched cyber keyword (str) or None if the title isn't cyber/IT."""
    if not title:
        return None
    if _NON_CYBER_RE.search(title):
        return None
    if _PHYSICAL_RE.search(title) and not _STRONG_RE.search(title):
        return None
    m = _CYBER_RE.search(title)
    if m:
        return m.group(0).lower()
    if _IT_RE.search(title):
        return "IT"
    if _RISK_RE.search(title) and _RISK_QUALIFIER_RE.search(title):
        return "risk/compliance"
    return None


# ---------------------------------------------------------------- level match
_SENIOR_RE = re.compile(
    r"\b(senior|sr|staff|principal|lead|manager|mgr|director|architect|head|vp|"
    r"vice president|chief|distinguished|fellow|executive|supervisor|experienced)\b", re.I)
_ROMAN_RE = re.compile(r"(?<![A-Za-z])(?:II|III|IV|V|VI|VII)(?![A-Za-z])")  # case-sensitive
_LEVEL_RE = re.compile(r"\b(?:level|lvl|grade|tier|l|t|ic|p)\s*-?\s*([2-9]|\d{2,})\b", re.I)
_TRAILING_NUM_RE = re.compile(
    r"\b(?:analyst|engineer|specialist|administrator|technician|associate|developer)\s+([2-9])\b", re.I)
_YEARS_RE = re.compile(r"(\d{1,2})\s*\+?\s*(?:or more\s+)?(?:years|yrs)", re.I)


def is_entry_level(title: str, description: str = "", max_years=None) -> bool:
    """True unless the title carries a senior/level-2+ marker. No marker => entry."""
    if _SENIOR_RE.search(title) or _ROMAN_RE.search(title):
        return False
    if _LEVEL_RE.search(title) or _TRAILING_NUM_RE.search(title):
        return False
    if max_years is not None and description:
        yrs = [int(y) for y in _YEARS_RE.findall(strip_html(description)) if int(y) < 30]
        if yrs and min(yrs) > max_years:
            return False
    return True


# ------------------------------------------------------------------- location
_US_CODES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IA KS KY LA ME MD MA MI MN MS MO MT "
                "NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split())
_US_NAMES = [
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware",
    "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky",
    "louisiana", "maine", "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey", "new mexico",
    "new york", "north carolina", "north dakota", "ohio", "oklahoma", "oregon", "pennsylvania",
    "rhode island", "south carolina", "south dakota", "tennessee", "texas", "utah", "vermont",
    "virginia", "washington", "wisconsin", "wyoming",
]
_US_NAME_RE = re.compile(r"\b(?:" + "|".join(_US_NAMES) + r")\b", re.I)
_US_CITY_RE = re.compile(
    r"\b(new york|nyc|san francisco|seattle|austin|chicago|boston|atlanta|dallas|denver|los angeles|"
    r"san jose|mclean|reston|arlington|plano|redmond|mountain view|sunnyvale|santa clara|cupertino|"
    r"san diego|houston|charlotte|indianapolis|washington,? d\.?c\.?)\b", re.I)
_US_WORD_RE = re.compile(r"\b(united states|usa|u\.s\.a?\.?|us)\b", re.I)
_FOREIGN_RE = re.compile(
    r"\b(india|canada|germany|united kingdom|uk|ireland|china|japan|singapore|israel|brazil|mexico|"
    r"france|australia|poland|spain|netherlands|philippines|costa rica)\b", re.I)


def location_ok(loc: str) -> bool:
    """US or remote anywhere. Empty location is kept (shown as Unknown)."""
    if not loc:
        return True
    low = loc.lower()
    if "remote" in low or "anywhere" in low or "work from home" in low:
        return True
    if _US_WORD_RE.search(loc) or _US_NAME_RE.search(loc) or _US_CITY_RE.search(loc):
        return True
    if _FOREIGN_RE.search(loc):
        return False
    for code in re.findall(r",\s*([A-Z]{2})\b", loc):
        if code in _US_CODES and code != "IN":  # IN is ambiguous with India
            return True
    return False


# ------------------------------------------------------------------ salary
_SAL_RE = re.compile(
    r"\$\s?\d{2,3}(?:,\d{3})+(?:\.\d+)?(?:\s*(?:-|–|—|to)\s*\$?\s?\d{2,3}(?:,\d{3})+(?:\.\d+)?)?"
    r"|\$\s?\d{2,3}(?:\.\d+)?\s?[kK]\s*(?:-|–|—|to)\s*\$?\s?\d{2,3}(?:\.\d+)?\s?[kK]"
    r"|\$\s?\d{2,3}\.\d{2}\s*(?:-|–|—|to)\s*\$?\s?\d{2,3}\.\d{2}(?:\s*(?:/|per)\s*(?:hr|hour))?")


def strip_html(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def find_salary(text: str) -> str:
    """First one or two salary ranges found in free text, else ''."""
    found = []
    for m in _SAL_RE.finditer(strip_html(text)):
        s = m.group(0).strip()
        if s not in found:
            found.append(s)
        if len(found) == 2:
            break
    return " / ".join(found)


# -------------------------------------------------------------------- dates
def parse_iso(s):
    """ISO-8601 string -> aware UTC datetime (or None)."""
    if not s:
        return None
    try:
        s = s.strip().replace("Z", "+00:00")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            s += "T00:00:00+00:00"
        dt = datetime.fromisoformat(re.sub(r"(\.\d{3})\d+", r"\1", s))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def parse_relative(text: str, now=None):
    """'Posted Today' / 'Yesterday' / '3 days ago' / 'Nov 25, 2026' -> (datetime, date_only)."""
    now = now or datetime.now(timezone.utc)
    t = (text or "").lower()
    if re.search(r"\b(today|just posted|just now|\d+\s*(?:hours?|hrs?|minutes?|mins?) ago)", t):
        return now, True
    if "yesterday" in t:
        return now - timedelta(days=1), True
    m = re.search(r"(\d+)\+?\s*days? ago", t)
    if m:
        return now - timedelta(days=int(m.group(1))), True
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", t)
    if m:
        return parse_iso(m.group(1)), True
    m = re.search(r"\b([a-z]{3,9})\.? (\d{1,2}),? (\d{4})\b", t)
    if m:
        for fmt in ("%B %d %Y", "%b %d %Y"):
            try:
                dt = datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", fmt)
                return dt.replace(tzinfo=timezone.utc), True
            except ValueError:
                pass
    return None, False


def in_window(posted, date_only: bool, hours: int, now=None) -> bool:
    """Timestamp sources: within `hours`. Date-only sources: on/after the cutoff's calendar day."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    if posted is None:
        return True  # unknown date: kept, flagged in the report
    if date_only:
        return posted.date() >= cutoff.date()
    return posted >= cutoff
