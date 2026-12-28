"""One collection for all IEEE and arXiv views, with per-section fallbacks."""
import json
import os
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import requests

from backend import arxiv as ar, citation_cache as citations, fetcher, openalex as oa, supplements
from backend.catalog import build
from backend.services import Service
from backend.snapshot import entries, save_snapshot, validate


def shared_search(provider, counts, service=None):
    service = service or Service("Semantic Scholar", 32)
    search = provider.search_s2

    @lru_cache(maxsize=128)
    def query(text, limit, offset, year_from, year_to):
        if service.blocked or service.calls >= 20 or normalized.consecutive_errors >= 3:
            return None
        # Reserve requests for other sections and batch citation refresh.
        if offset >= 300:
            return None
        response = search(text, limit=limit, offset=offset, year_from=year_from,
                          year_to=year_to, service=service)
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


def collect(provider, old_ar, old_ie, counts, *, service=None, rotation=0, crossref_ok=False):
    search = shared_search(provider, counts, service)
    skip_scholar = service is not None and not service.budget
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
    if skip_scholar:
        high = old_ar["high_citation"]
        ieee_latest, ieee_high = old_ie["latest"], old_ie["high_cited"]
        print("Semantic Scholar key unavailable. Reusing the saved index without anonymous calls.")
    else:
        high = section("high_citation", lambda: ar.fetch_high_citation_papers(search),
                       old_ar["high_citation"], 200)
        ieee_latest = section("IEEE PTC", lambda: provider.fetch_cbf_papers_ieee(
            refined_codes=["PTC"], max_results=300, search=search), old_ie["latest"], 300)
        ieee_high = section("IEEE high", lambda: provider.fetch_high_cited_cbf(
            min_citations=30, max_results=200, search=search), old_ie["high_cited"], 200)
    if len(reused) == (1 if skip_scholar else 4) and not crossref_ok:
        raise RuntimeError("All primary sources failed; preserving the published snapshot")

    if high is not old_ar["high_citation"]:
        ar.enrich_arxiv_subjects(high)
    previous = {name: (primary, related) for name, primary, related in old_ar["authors"]}
    errors_before_authors = search.errors
    authors = section("authors", lambda: ar.build_authors(
        high, latest, search, previous, -1 if skip_scholar else rotation), old_ar["authors"])
    if search.errors > errors_before_authors and "authors" not in reused:
        partial.append("authors")
    print(f"Scholar searches failed or skipped: {search.errors}")
    conferences = section("conferences", lambda: ar.build_conference_groups(
        ar.fetch_conference_papers(root)) if root is not None else [], old_ar["conferences"])
    return dict(latest=ieee_latest, high_cited=ieee_high, arxiv=[preprint(p) for p in latest],
                high_citation=high, authors=authors, conferences=conferences,
                fallback=sorted(reused + partial))


def mark_verified(data, cache):
    """Only an explicit count from the citation service verifies a zero."""
    by_id = {pid: row for row in cache.values() for pid in row.get("s2", [])}
    for group, _, _, p in entries(data):
        # OpenAlex search hits carry independent counts and verification dates.
        if group == "openalex":
            continue
        aid, pid = citations.ids(p)
        record = cache.get(aid) or cache.get(pid) or by_id.get(pid)
        p["citationVerified"] = bool(record and record["count"] == p["citations"])
        if p["citationVerified"] and record.get("checked"):
            p["citationChecked"] = record["checked"]
        else:
            p.pop("citationChecked", None)


def refresh(old, previous_counts, now, *, force=False):
    validate(old)
    # Rebuild the arXiv seed format from the single shared preprint list.
    seeds = [dict(arxiv_id=p["arxivId"], **{key: p[key] for key in
                 ("title", "date", "authors", "abstract", "subjects", "url", "citations")})
             for p in old["arxiv"]]
    counts = {}
    previous = deepcopy(old)
    scholar = Service("Semantic Scholar", 32 if os.getenv("S2_API_KEY") else 0)
    crossref = Service("Crossref", 2)
    openalex = Service("OpenAlex", 32)
    works, observed, missing = oa.discover(openalex, now.date(), previous.get("openalex", []))
    published, cross_counts, ok = supplements.discover(
        crossref, now.date(), previous.get("published", []))
    data = collect(fetcher, dict(previous, latest=seeds), previous, counts, service=scholar,
                   rotation=now.date().toordinal() % 6, crossref_ok=ok or bool(observed))
    data["published"] = published
    if not ok:
        data["fallback"].append("Crossref")
    rows = [entry[-1] for entry in sorted(entries(data), key=lambda entry: entry[2])]
    cache = previous_counts
    if scholar.budget:
        cache = citations.synchronize(rows, previous_counts, counts, now.date(),
                                      lookup=lambda keys: citations.batch_counts(keys, scholar), force=force)
    for key, minimum in (("high_citation", 100), ("high_cited", 30)):
        data[key] = [p for p in data[key] if p["citations"] >= minimum]
    mark_verified(data, cache)
    data["openalex"] = works
    data["fallback"].extend(missing)
    data["supplementalCitations"] = supplements.supplement(
        data, old.get("supplementalCitations", {}), cross_counts, openalex, now.date(), force=force, observed=observed)
    # Convert group tuples to arrays before comparing with the previous JSON.
    data = json.loads(json.dumps(data))
    data["updated"] = old["updated"]
    if data != old:
        data["updated"] = now.isoformat()
    catalog = build(data)
    mode = "full citation recheck" if force else "scheduled cache policy"
    report = [f"## CBF collection ({mode})", "",
              "| Source | HTTP calls | With key | HTTP 200 | HTTP 401/403 | HTTP 429 | Paused |",
              "| --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for provider in (scholar, crossref, openalex):
        report.append(f"| {provider.name} | {provider.calls} | {provider.keyed_calls} | "
                      f"{provider.successes} | {provider.auth_errors} | {provider.throttles} | "
                      f"{provider.blocked} |")
    report.append(f"\nEstimated OpenAlex usage: USD {openalex.estimated_credits / 10000:.4f}.")
    report.extend(["", f"OpenAlex search matched {len(observed)} identifiers. "
                   f"PTC: {catalog['counts']['latest']}, 30+: {catalog['counts']['high_cited']}, "
                   f"100+: {catalog['counts']['high_citation']}."])
    report.extend(["", "Sections with fallback data: " + (", ".join(data["fallback"]) or "none")])
    report.extend(["", "| Library | Papers | Semantic Scholar | OpenAlex | Crossref | Unverified |",
                   "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for label, core in (("CBF", True), ("Related", False)):
        counts = Counter(p["citationSource"] for p in catalog["papers"] if bool(p["sources"]) == core)
        report.append(f"| {label} | {sum(counts.values())} | {counts['Semantic Scholar']} | "
                      f"{counts['OpenAlex']} | {counts['Crossref']} | {counts['']} |")
        if core and counts[""]:
            print(f"::warning::{counts['']} core papers still lack verified citation counts")
    report.extend(["", "Coverage includes retained counts. See the dates in each paper’s source details."])
    print("\n".join(report))
    if os.getenv("GITHUB_STEP_SUMMARY") and os.getenv("CBF_COLLECTION") == "1":
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write("\n".join(report) + "\n")
    return data, dict(sorted(cache.items()))


def main():
    root = Path(__file__).resolve().parents[1]
    papers, citations_file = root / "papers_data.json", root / "citations.json"
    data, cache = refresh(json.loads(papers.read_text(encoding="utf-8")),
                          json.loads(citations_file.read_text(encoding="utf-8")),
                          datetime.now(timezone.utc), force=os.getenv("CBF_RECHECK_ALL") == "true")
    save_snapshot(papers, data)
    save_snapshot(citations_file, cache)


if __name__ == "__main__":
    main()
