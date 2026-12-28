"""One collection for all IEEE and arXiv views, with per-section fallbacks."""
import json
from copy import deepcopy
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import requests

from backend.snapshot import entries, save_snapshot, validate
from backend import arxiv as ar, citation_cache as citations, fetcher


def shared_search(provider, counts):
    search = provider.search_s2

    @lru_cache(maxsize=128)
    def query(text, limit, offset, year_from, year_to):
        # The provider already backs off on HTTP 429. Avoid multiplying that
        # backoff by three for every author and every keyword on a shared IP.
        if normalized.author_mode and normalized.consecutive_errors >= 3:
            return None
        time.sleep(max(0, 1.05 - (time.monotonic() - normalized.last_request)))
        normalized.last_request = time.monotonic()
        response = search(text, limit=limit, offset=offset, year_from=year_from,
                          year_to=year_to, retries=1 if normalized.author_mode else 2)
        if response is not None:
            try:
                for row in response.json()["data"]:
                    if row.get("paperId") and citations.valid(row.get("citationCount")):
                        counts[row["paperId"]] = row["citationCount"]
                        aid, _ = citations.ids({"arxivId": (row.get("externalIds") or {}).get("ArXiv")})
                        if aid:
                            counts[aid] = row["citationCount"]
            except (AttributeError, ValueError, KeyError, TypeError):
                response = None
        return response

    def normalized(text, limit=100, offset=0, year_from=None, year_to=None):
        response = query(text, limit, offset, year_from, year_to)
        if response is None:
            normalized.errors += 1
            normalized.consecutive_errors += 1
        else:
            normalized.consecutive_errors = 0
        return response

    normalized.errors = normalized.consecutive_errors = 0
    normalized.last_request = 0
    normalized.author_mode = False
    return normalized


def preprint(p):
    return {
        "paperId": "arxiv:" + p["arxiv_id"], "arxivId": p["arxiv_id"],
        "venueLabel": "arXiv", "venue": "", "journal": "", "doi": "", "year": None,
        **{k: p[k] for k in ("title", "date", "authors", "abstract", "subjects", "url", "citations")},
    }


def merge_partial(fresh, previous, limit):
    """A subset of successful search pages must not erase the other queries."""
    papers, ids, titles = [], set(), set()
    for p in fresh + previous:
        pid = p.get("paperId") or p.get("paper_id")
        title = " ".join(p["title"].lower().split())
        if (pid and pid in ids) or title in titles:
            continue
        papers.append(p)
        ids.add(pid)
        titles.add(title)
    return papers[:limit]


def collect(provider, old_ar, old_ie, counts):
    search = shared_search(provider, counts)
    reused = []
    partial = []

    def section(name, fetch, backup, limit=None):
        errors_before = search.errors
        try:
            rows = fetch()
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as exc:
            print(f"::warning::{name} fetch error: {exc}")
            rows = []
        if rows:
            if limit and search.errors > errors_before:
                print(f"::warning::Partial {name}, merging with previous snapshot")
                partial.append(name)
                rows = merge_partial(rows, backup, limit)
            print(f"{name}: {len(rows)}")
            return rows
        if not backup:
            raise RuntimeError(f"Missing {name} and no valid fallback")
        print(f"::warning::Using previous {name}")
        reused.append(name)
        return backup

    root = ar.fetch_cbf_feed()
    latest = section("preprints", lambda: ar.latest_from_feed(root) if root is not None else [],
                     old_ar["latest"])
    high = section("high_citation", lambda: ar.fetch_high_citation_papers(search),
                   old_ar["high_citation"], 200)
    ieee_latest = section("IEEE PTC", lambda: provider.fetch_cbf_papers_ieee(
        refined_codes=["PTC"], max_results=300, search=search), old_ie["latest"], 300)
    ieee_high = section("IEEE high", lambda: provider.fetch_high_cited_cbf(
        min_citations=30, max_results=200, search=search), old_ie["high_cited"], 200)
    if len(reused) == 4:
        raise RuntimeError("All primary sources failed; keeping both published snapshots")

    if high is not old_ar["high_citation"]:
        ar.enrich_arxiv_subjects(high)
    previous = {name: (primary, related) for name, primary, related in old_ar["authors"]}
    search.author_mode = True
    search.consecutive_errors = 0
    errors_before_authors = search.errors
    authors = section("authors", lambda: ar.build_authors(high, latest, search, previous),
                      old_ar["authors"])
    if search.errors > errors_before_authors and "authors" not in reused:
        partial.append("authors")
    print(f"Searches failed or skipped: {search.errors}")
    conferences = section("conferences", lambda: ar.build_conference_groups(
        ar.fetch_conference_papers(root)) if root is not None else [], old_ar["conferences"])
    return dict(latest=ieee_latest, high_cited=ieee_high, arxiv=[preprint(p) for p in latest],
                high_citation=high, authors=authors, conferences=conferences,
                fallback=sorted(reused + partial))


def mark_verified(data, cache):
    """Only an explicit count from the citation service verifies a zero."""
    by_id = {pid: row for row in cache.values() for pid in row.get("s2", [])}
    for _, _, _, p in entries(data):
        aid, pid = citations.ids(p)
        record = cache.get(aid) or cache.get(pid) or by_id.get(pid)
        p["citationVerified"] = bool(record and record["count"] == p["citations"])


def refresh(old, previous_counts, now):
    validate(old)
    # Rebuild the arXiv seed format from the single shared preprint list.
    seeds = [dict(arxiv_id=p["arxivId"], **{key: p[key] for key in
                 ("title", "date", "authors", "abstract", "subjects", "url", "citations")})
             for p in old["arxiv"]]
    counts = {}
    previous = deepcopy(old)
    data = collect(fetcher, dict(previous, latest=seeds), previous, counts)
    rows = [p for _, _, _, p in entries(data)]
    cache = citations.synchronize(rows, previous_counts, counts, now.date())
    for key, minimum in (("high_citation", 100), ("high_cited", 30)):
        data[key] = [p for p in data[key] if p["citations"] >= minimum]
    mark_verified(data, cache)
    # Convert group tuples to arrays before comparing with the previous JSON.
    data = json.loads(json.dumps(data))
    data["updated"] = old["updated"]
    if data != old:
        data["updated"] = now.isoformat()
    validate(data)
    return data, dict(sorted(cache.items()))


def main():
    root = Path(__file__).resolve().parents[1]
    papers, citations_file = root / "papers_data.json", root / "citations.json"
    data, cache = refresh(json.loads(papers.read_text(encoding="utf-8")),
                          json.loads(citations_file.read_text(encoding="utf-8")),
                          datetime.now(timezone.utc))
    save_snapshot(papers, data)
    save_snapshot(citations_file, cache)


if __name__ == "__main__":
    main()
