"""
Thread-safe collector for failures that would otherwise be silent (HTTP errors, bad JSON,
failed detail calls). Adapters report here; `main.py scrape` writes a summary to
output/last_run.json and `main.py coverage` prints it.
"""
from __future__ import annotations

import threading


class Diagnostics:
    def __init__(self):
        self._lock = threading.Lock()
        self._tl = threading.local()
        self.http = {}      # company -> [{"url", "status"}]
        self.enrich = {}    # company -> [{"url", "reason"}]

    def begin(self, company):
        """Attribute subsequent failures on this thread to `company`."""
        self._tl.company = company

    def current(self):
        return getattr(self._tl, "company", "-")

    def http_failure(self, url, status):
        with self._lock:
            self.http.setdefault(self.current(), []).append({"url": url[:200], "status": status})

    def enrich_failure(self, url, reason):
        with self._lock:
            self.enrich.setdefault(self.current(), []).append({"url": (url or "")[:200], "reason": reason})

    def summary(self, company):
        with self._lock:
            h, e = self.http.get(company, []), self.enrich.get(company, [])
            return {"http_failure_count": len(h), "http_failures": h[:5],
                    "enrich_failure_count": len(e), "enrich_failures": e[:5]}

    def reset(self):
        with self._lock:
            self.http.clear()
            self.enrich.clear()


DIAG = Diagnostics()
