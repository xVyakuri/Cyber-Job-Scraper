"""robots.txt check used before the browser scraper opens a custom careers page."""
from __future__ import annotations

import logging
import threading
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

log = logging.getLogger("jobscraper")


class Robots:
    def __init__(self, session, agent="*"):
        self.session, self.agent = session, agent
        self._cache, self._lock = {}, threading.Lock()

    def allowed(self, url):
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        with self._lock:
            rp = self._cache.get(base)
            if rp is None:
                rp = self._cache[base] = self._load(base)
        return rp.can_fetch(self.agent, url)

    def _load(self, base):
        rp = RobotFileParser()
        try:
            r = self.session.get(base + "/robots.txt", timeout=15)
        except Exception as e:                      # unreachable robots.txt: don't block
            log.warning("robots.txt unreachable for %s (%s); allowing", base, type(e).__name__)
            rp.allow_all = True
            return rp
        if r.status_code == 200:
            rp.parse(r.text.splitlines())
        elif r.status_code >= 500:
            rp.disallow_all = True                  # server error: be conservative
        else:
            rp.allow_all = True                     # 4xx: no robots file
        return rp
