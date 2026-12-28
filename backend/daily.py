"""One collection for all IEEE and arXiv views, with per-section fallbacks."""
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import requests

from backend import arxiv as ar, openalex as oa, supplements
from backend.catalog import build
from backend.services import Service
from backend.snapshot import save_snapshot, validate


def preprint(p):
    return {
        "paperId": "arxiv:" + p["arxiv_id"], "arxivId": p["arxiv_id"],
        "venueLabel": "arXiv", "venue": "", "journal": "", "doi": "", "year": None,
        **{k: p[k] for k in ("title", "date", "authors", "abstract", "subjects", "url")},
    }


def collect(old, *, other_sources_ok):
    """Project one Atom feed into all views, retaining existing index memberships."""
    root = ar.fetch_cbf_feed()
    fallback = []

    def section(name, fetch, backup):
        if root is not None:
            try:
                rows = fetch()
                if rows:
                    return rows
            except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
                print(f"::warning::{name} fetch error")
        fallback.append(name)
        return backup

    fields = ("title", "date", "authors", "abstract", "subjects", "url")
    previous = [dict(arxiv_id=p["arxivId"], **{key: p[key] for key in fields}) for p in old["arxiv"]]
    latest = section("preprints", lambda: ar.latest_from_feed(root), previous)
    if "preprints" in fallback and not other_sources_ok:
        raise RuntimeError("All primary sources failed; preserving the published snapshot")
    prior = {name: (primary, related) for name, primary, related in old["authors"]}
    authors = section("authors", lambda: ar.build_authors(old["high_citation"], latest, prior), old["authors"])
    conferences = section("conferences", lambda: ar.build_conference_groups(
        ar.fetch_conference_papers(root)), old["conferences"])
    return dict(latest=old["latest"], high_cited=old["high_cited"], arxiv=[preprint(p) for p in latest],
                high_citation=old["high_citation"], authors=authors, conferences=conferences,
                fallback=sorted(fallback))


def refresh(old, now, *, force=False):
    validate(old)
    crossref = Service("Crossref", 2)
    openalex = Service("OpenAlex", 32)
    works, observed, missing = oa.discover(openalex, now.date(), old.get("openalex", []))
    published, cross_counts, ok = supplements.discover(crossref, now.date(), old.get("published", []))
    data = collect(old, other_sources_ok=ok or bool(observed))
    data["published"] = published
    if not ok:
        data["fallback"].append("Crossref")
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
              "| --- | ---: | ---: | ---: | ---: | --- |"]
    for provider in (crossref, openalex):
        report.append(f"| {provider.name} | {provider.calls} | {provider.keyed_calls} | "
                      f"{provider.successes} | {provider.auth_errors} | {provider.throttles} | "
                      f"{provider.blocked} |")
    report.append(f"\nEstimated OpenAlex usage: USD {openalex.estimated_credits / 10000:.4f}.")
    report.extend(["", f"OpenAlex search matched {len(observed)} identifiers. "
                   f"PTC: {catalog['counts']['latest']}, 30+: {catalog['counts']['high_cited']}, "
                   f"100+: {catalog['counts']['high_citation']}."])
    report.extend(["", "Sections with fallback data: " + (", ".join(data["fallback"]) or "none")])
    report.extend(["", "| Library | Papers | OpenAlex | Crossref | Unverified |",
                   "| --- | ---: | ---: | ---: | ---: |"])
    for label, core in (("CBF", True), ("Related", False)):
        counts = Counter(p["citationSource"] for p in catalog["papers"] if bool(p["sources"]) == core)
        report.append(f"| {label} | {sum(counts.values())} | "
                      f"{counts['OpenAlex']} | {counts['Crossref']} | {counts['']} |")
        if core and counts[""]:
            print(f"::warning::{counts['']} core papers still lack verified citation counts")
    report.extend(["", "Coverage includes retained counts. See the dates in each paper’s source details."])
    print("\n".join(report))
    if os.getenv("GITHUB_STEP_SUMMARY") and os.getenv("CBF_COLLECTION") == "1":
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write("\n".join(report) + "\n")
    return data


def main():
    root = Path(__file__).resolve().parents[1]
    papers = root / "papers_data.json"
    data = refresh(json.loads(papers.read_text(encoding="utf-8")), datetime.now(timezone.utc),
                   force=os.getenv("CBF_RECHECK_ALL") == "true")
    save_snapshot(papers, data)


if __name__ == "__main__":
    main()
