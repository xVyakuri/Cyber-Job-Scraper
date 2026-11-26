"""
Hand-curated starting points, keyed by ticker: (platform, ats_id, careers_url).
These come from public knowledge and are NOT guaranteed current. `python main.py verify`
probes every entry and marks failures so they can be fixed or removed.
ats_id formats: greenhouse/lever/ashby/smartrecruiters = slug; workday = tenant|wdN|site;
oracle = host|siteNumber; custom = (blank) with a careers_url ('{query}' is replaced by a search term).
"""

SEEDS = {
    # Workday
    "NVDA": ("workday", "nvidia|wd5|NVIDIAExternalCareerSite", ""),
    "CRWD": ("workday", "crowdstrike|wd5|crowdstrikecareers", ""),
    "INTC": ("workday", "intel|wd1|External", ""),
    "DELL": ("workday", "dell|wd1|External", ""),
    "HPQ": ("workday", "hp|wd5|ExternalCareerSite", ""),
    "CRM": ("workday", "salesforce|wd12|External_Career_Site", ""),
    "ADBE": ("workday", "adobe|wd5|external_experienced", ""),
    "WMT": ("workday", "walmart|wd5|WalmartExternal", ""),
    "TGT": ("workday", "target|wd5|targetcareers", ""),
    "CMCSA": ("workday", "comcast|wd5|Comcast_Careers", ""),
    "TMUS": ("workday", "tmobile|wd1|External", ""),
    "MA": ("workday", "mastercard|wd1|CorporateCareers", ""),
    "WDAY": ("workday", "workday|wd5|Workday", ""),
    "PYPL": ("workday", "paypal|wd1|jobs", ""),
    "PFE": ("workday", "pfizer|wd1|PfizerCareers", ""),
    "BA": ("workday", "boeing|wd1|EXTERNAL_CAREERS", ""),
    "LMT": ("workday", "lockheedmartin|wd1|LMCareers", ""),
    "NOC": ("workday", "ngc|wd1|Northrop_Grumman_External_Site", ""),
    "C": ("workday", "citi|wd5|2", ""),
    "WFC": ("workday", "wf|wd1|WellsFargoJobs", ""),
    "COF": ("workday", "capitalone|wd12|Capital_One", ""),
    "QCOM": ("workday", "qualcomm|wd5|External", ""),
    "AMD": ("workday", "amd|wd1|AMD", ""),
    "TXN": ("workday", "ti|wd5|External", ""),
    "MU": ("workday", "micron|wd1|External", ""),
    "AMAT": ("workday", "amat|wd1|External", ""),
    # Oracle HCM
    "JPM": ("oracle", "jpmc.fa.oraclecloud.com|CX_1001", ""),
    # Direct API
    "AMZN": ("amazon", "amazon", "https://www.amazon.jobs"),
    # Greenhouse
    "NET": ("greenhouse", "cloudflare", ""),
    "OKTA": ("greenhouse", "okta", ""),
    "DDOG": ("greenhouse", "datadog", ""),
    "ABNB": ("greenhouse", "airbnb", ""),
    "PINS": ("greenhouse", "pinterest", ""),
    "HOOD": ("greenhouse", "robinhood", ""),
    "COIN": ("greenhouse", "coinbase", ""),
    "RDDT": ("greenhouse", "reddit", ""),
    "LYFT": ("greenhouse", "lyft", ""),
    "MDB": ("greenhouse", "mongodb", ""),
    "ZS": ("greenhouse", "zscaler", ""),
    # Lever / SmartRecruiters
    "PLTR": ("lever", "palantir", ""),
    "V": ("smartrecruiters", "Visa", ""),
    "NOW": ("smartrecruiters", "ServiceNow", ""),
    "ABBV": ("smartrecruiters", "AbbVie", ""),
    # Custom career sites (best-effort browser scraping; selectors are generic)
    "AAPL": ("custom", "", "https://jobs.apple.com/en-us/search?search={query}"),
    "GOOGL": ("custom", "", "https://www.google.com/about/careers/applications/jobs/results/?q={query}"),
    "GOOG": ("custom", "", "https://www.google.com/about/careers/applications/jobs/results/?q={query}"),
    "META": ("custom", "", "https://www.metacareers.com/jobs?q={query}"),
    "MSFT": ("custom", "", "https://apply.careers.microsoft.com/careers?query={query}"),
    "TSLA": ("custom", "", "https://www.tesla.com/careers/search/?query={query}"),
    "NFLX": ("custom", "", "https://explore.jobs.netflix.net/careers?query={query}"),
    "BAC": ("custom", "", "https://careers.bankofamerica.com/en-us/job-search?q={query}"),
    "CSCO": ("custom", "", "https://jobs.cisco.com/jobs/SearchJobs/{query}"),
    "PANW": ("custom", "", "https://jobs.paloaltonetworks.com/en/search-jobs?keywords={query}"),
}
