"""Checkpoint so an interrupted scrape can be resumed with `scrape --resume`."""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone

from adapters import Job
from filters import parse_iso


def job_to_dict(j):
    return {"company": j.company, "title": j.title, "location": j.location, "url": j.url,
            "posted": j.posted.isoformat() if j.posted else None, "date_only": j.date_only,
            "salary": j.salary, "source": j.source, "extra": {k: v for k, v in j.extra.items()
                                                              if isinstance(v, (str, int, float, bool, type(None)))}}


def dict_to_job(d):
    return Job(d["company"], d["title"], d["location"], d["url"], parse_iso(d["posted"]),
               d["date_only"], d["salary"], d["source"], extra=d.get("extra", {}))


class Checkpoint:
    def __init__(self, outdir, hours, resume=False):
        os.makedirs(outdir, exist_ok=True)
        self.path = os.path.join(outdir, "checkpoint.json")
        self.meta = {"date": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "hours": hours}
        self.done, self._lock = {}, threading.Lock()
        if resume:
            try:
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("meta") == self.meta:      # same day + same window only
                    self.done = data["done"]
            except (OSError, ValueError, KeyError):
                pass
        self._flush()

    @staticmethod
    def key(row):
        return f"{row['ats_platform']}|{row['ats_id']}"

    def has(self, key):
        return key in self.done

    def get(self, key):
        return [dict_to_job(d) for d in self.done[key]]

    def put(self, key, jobs):
        with self._lock:
            self.done[key] = [job_to_dict(j) for j in jobs]
            self._flush()

    def _flush(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"meta": self.meta, "done": self.done}, f)
        os.replace(tmp, self.path)
