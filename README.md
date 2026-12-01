# Entry-Level Cybersecurity Job Scraper
This repository finds entry-level cybersecurity and IT jobs posted in the last 24 hours on the company's own career site hosted by either Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Oracle HCM, Amazon, or another browser fallback for the top 500 companies by market cap on companiesmarketcap.com.

Do note that this repository neither tailors the application nor sends an application. 

## Setup (Python 3.9+)
```
python3 -m venv venv
source venv/bin/activate or .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```
Use the following if you do not want to unrestrict the Execution Policy
```
powershell.exe -ExecutionPolicy Bypass -NoProfile .\venv\Scripts\Activate.ps1
```

## Test Install and Functionality (Optional)
```
python tests/test_filters.py && python tests/test_pipeline.py
```

## Usage
```
python main.py companies    # Build companies_ats.csv for the top 500 and their careers platform
python main.py detect       # Detects career pages that are unknown
python main.py verify       # Probes each row to make sure queries are right
python main.py scrape       # Scrapes and generates an output table of these positions into an html file
```
Noteable flags for `scrape` functionality: 
| Flag | Function |
| ---- | -------- |
| `--hours 24` | Scrapes positions up to how long ago it was posted |
| `--company cisco` | Scrapes specifically for a company |
| `--limit 50` | Limit output amount |
| `--no-browser` | Scrapes jobs that use no browser |
| `--max-years 2` | Filters out any jobs that demands this amount of years of experience |

## Companies
The file `companies_ats.csv` stores several key components for scraping, including `rank`, `company`, `ticker`, `country`, `market_cap_usd`, `ats_platform`, `ats_id`, `careers_url`, `confidence`, `status`, `notes`
- `ats_id`: Greenhouse/Lever/Ashby/SmartRecruiters = board slug, Workday = `tenant|wdN|site`, Oracle = `host|siteNumber`.
- `confidence`: `seed` (Manual Configuration), `high` (Auto-detected with matching company names), `low` (Auto-detected with matching slug only), skipped unless `--include-low-confidence`, `manual` (Your edit, preserved on rebuilds), `none`.
- `unknown` rows: Finds the careers URL, then set `ats_platform=custom` and `careers_url` (Use `{query}` as the search term placeholder), or the real ATS + `ats_id`, and set `confidence=manual`.
- Find a Workday site and open the company's job page via, `https://TENANT.wdN.myworkdayjobs.com/SITE/...`

## Filters (`filters.py`)
- Cyber/IT matching (broad): Scrapes any job with security/cyber, plus pentest, SOC, IAM, GRC, vulnerability, threat, incident response, forensics, network analyst/engineer, systems engineer/admin, IT. Risk/compliance/audit titles count only with a tech/security qualifer (so that "Credit Risk Analyst" is dropped). Physical security, sales, legal, recruiting, etc. are excluded.
- Entry Level: Drops senior, sr., staff, principal, lead, manager, director, architect, head, VP, chief, II/III/IV, level/grade/tier 2+, L2+, "Analyst 2". Any title with no level marker or indicator are kepts.
- Location: Only scrapes positions in the United States or anything remote.
- Timestamp: Timestamp sources must be within 24 hours, where it has to be posted either today or yesterday. Missing dates are kept and shown as "Date unknown"

## Limits
- Greenhouse's date is `first_published`, some boards only expose `updated_at`, which can reflect repostings.
- Browser scraping of custom sites is generic best-effort and some sites block bots and automated scripts.
- Salary is shown only when the posting publishes it, otherwise as "Not listed"
- Seeds in seeds.py come from public knowledge and can go stale. Run `verify` and fix failures.

## Tests
Run the following command to verify the pipeline: `python tests/test_filters.py` and `python tests/test_pipeline.py`