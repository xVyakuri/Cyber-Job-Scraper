"""Run-to-run history (seen.json) and within-run merging of the same posting at many locations."""
from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone

SEEN_FILE = "seen.json"
RETENTION_DAYS = 14


def job_key(j):
    return (j.url or f"{j.company}|{j.title}|{j.location}").strip().lower()


def _path(outdir):
    return os.path.join(outdir, SEEN_FILE)


def load_seen(outdir, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        with open(_path(outdir), encoding="utf-8") as f:
            seen = json.load(f)
    except (OSError, ValueError):
        return {}
    cutoff = (now - timedelta(days=RETENTION_DAYS)).isoformat()
    return {k: v for k, v in seen.items() if v.get("last_seen", "") >= cutoff}


def split_seen(jobs, seen):
    fresh, repeat = [], []
    for j in jobs:
        (repeat if job_key(j) in seen else fresh).append(j)
    return fresh, repeat


def save_seen(outdir, seen, jobs, now=None):
    now = (now or datetime.now(timezone.utc)).isoformat()
    for j in jobs:
        k = job_key(j)
        seen[k] = {"first_seen": seen.get(k, {}).get("first_seen", now), "last_seen": now,
                   "company": j.company, "title": j.title}
    os.makedirs(outdir, exist_ok=True)
    tmp = _path(outdir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(seen, f, indent=1)
    os.replace(tmp, _path(outdir))


def reset_seen(outdir):
    try:
        os.remove(_path(outdir))
    except OSError:
        pass


def merge_locations(jobs, max_locs=3):
    """Same company + title at several locations/URLs -> one row listing the locations."""
    groups = {}
    for j in jobs:
        groups.setdefault((j.company.strip().lower(), j.title.strip().lower()), []).append(j)
    floor = datetime.min.replace(tzinfo=timezone.utc)
    out = []
    for g in groups.values():
        if len(g) == 1:
            out.append(g[0])
            continue
        locs = []
        for x in g:
            if x.location and x.location not in locs:
                locs.append(x.location)
        loc = "; ".join(locs[:max_locs]) + (f" (+{len(locs) - max_locs} more)" if len(locs) > max_locs else "")
        best = max(g, key=lambda x: x.posted or floor)
        out.append(replace(best, location=loc, salary=next((x.salary for x in g if x.salary), ""),
                           extra={**best.extra, "merged": len(g)}))
    return out
