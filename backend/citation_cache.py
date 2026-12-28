"""Persistent counts shared by the arXiv and IEEE views."""
import re
from collections import defaultdict
from datetime import date

import requests

from backend.services import Service

BATCH_URL = "https://api.semanticscholar.org/graph/v1/paper/batch"
RECHECK_DAYS = 1
RETENTION_DAYS = 60


def ids(p):
    aid = p.get("arxiv_id") or p.get("arxivId") or ""
    pid = p.get("paper_id") or p.get("paperId") or ""
    if pid.lower().startswith("arxiv:"):
        aid, pid = aid or pid.split(":", 1)[1], ""
    aid = re.sub(r"v[0-9]+$", "", aid, flags=re.I)
    if not pid and not aid and p.get("doi"):
        pid = "DOI:" + p["doi"].lower()
    return ("ARXIV:" + aid if aid else "", pid)


def valid(count):
    return type(count) is int and count >= 0


def batch_counts(keys, service=None):
    """Match replies by ID, never assign a count on the basis of position alone."""
    service = service or Service("Semantic Scholar", 12)
    found = {}
    for offset in range(0, len(keys), 100):
        chunk = keys[offset:offset + 100]
        try:
            response = service.request(BATCH_URL, params={"fields": "externalIds,citationCount"},
                                       body={"ids": chunk}, timeout=35)
            if response is None:
                if service.blocked or service.calls >= service.budget:
                    break
                continue
            results = response.json()
            if not isinstance(results, list):
                continue
        except (requests.RequestException, ValueError) as exc:
            print(f"::warning::Citation batch unavailable: {exc}")
            continue
        for item in results:
            if not isinstance(item, dict) or not valid(item.get("citationCount")):
                continue
            external = item.get("externalIds") or {}
            if not isinstance(external, dict):
                continue
            if any(v is not None and not isinstance(v, str)
                   for v in (external.get("ArXiv"), item.get("paperId"))):
                continue
            aid, pid = ids({"arxivId": external.get("ArXiv"), "paperId": item.get("paperId")})
            doi = external.get("DOI")
            for key in (aid, pid, "DOI:" + doi.lower() if isinstance(doi, str) else ""):
                if key in chunk:
                    found[key] = item["citationCount"]
    return found


def synchronize(papers, previous, counts, today, lookup=batch_counts, *, force=False):
    """Share one value across every occurrence, including failed-source fallbacks.

    counts contains only explicit citationCount fields observed in this run's
    search responses, never the placeholder zero used by arXiv records.
    """
    def age(record):
        return (today - date.fromisoformat(record["checked"])).days

    cache = {key: dict(row) for key, row in previous.items()
             if valid(row.get("count")) and age(row) <= RETENTION_DAYS}
    aliases = {pid: key for key, row in cache.items() for pid in row.get("s2", [])}
    for p in papers:
        aid, pid = ids(p)
        if aid and pid:
            aliases[pid] = aid

    groups = defaultdict(list)
    for p in papers:
        aid, pid = ids(p)
        key = aid or aliases.get(pid, pid)
        if key:
            groups[key].append(p)

    pending, current, links = [], {}, {}
    for key, rows in groups.items():
        pids = {pid for _, pid in map(ids, rows) if pid}
        pids.update(cache.get(key, {}).get("s2", []))
        links[key] = sorted(pid for pid in pids if aliases.get(pid, key) == key)
        # A previously S2-only record may have acquired an arXiv ID.
        for pid in links[key]:
            if pid != key and pid in cache:
                old = cache.pop(pid)
                if key not in cache or age(old) < age(cache[key]):
                    cache[key] = old
        observed = [counts[pid] for pid in [key, *links[key]] if valid(counts.get(pid))]
        if observed:
            current[key] = max(observed)
        elif force or key not in cache or age(cache[key]) >= RECHECK_DAYS:
            pending.append(key)

    # Input order puts core papers before related reading. Do not sort by ID.
    current.update(lookup(pending))
    print(f"Citations: {len(groups)} unique papers, {len(pending)} due for batch lookup, "
          f"{len(current)} counts observed.")
    for key, rows in groups.items():
        count = current.get(key)
        if valid(count):
            # Don't churn the persistent file solely for a new timestamp every day.
            if force or key not in cache or cache[key]["count"] != count or age(cache[key]) >= RECHECK_DAYS:
                cache[key] = {"count": count, "checked": today.isoformat()}
        if key in cache:
            cache[key]["s2"] = links[key]
            count = cache[key]["count"]
        else:
            # Keep usable input on errors without recording a successful lookup.
            count = max((p["citations"] for p in rows if valid(p.get("citations"))), default=0)
        for p in rows:
            p["citations"] = count
    return cache
