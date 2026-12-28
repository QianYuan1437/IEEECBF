"""Crossref discovery and independent citation observations for the combined library."""
import re
from datetime import date, timedelta
from html import unescape

from backend.citation_cache import ids, valid
from backend.fetcher import _extract_venue_label, _venue_matches_ieee
from backend.snapshot import entries

CROSSREF = "https://api.crossref.org/works"
OPENALEX = "https://api.openalex.org/works"
CBF = re.compile(r"\bcontrol[\s-]+barrier[\s-]+functions?\b", re.I)
ARXIV = re.compile(r"https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?$", re.I)
PREFIX = "10.48550/arxiv."


def doi(value):
    if not isinstance(value, str):
        return ""
    value = value.lower().strip().removeprefix("https://doi.org/")
    return value if re.fullmatch(r"10\.\d{4,9}/[^\s|,]+", value) else ""


def clean(text):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", text)).split())


def crossref_paper(item, today):
    key = doi(item.get("DOI"))
    title = clean(item["title"][0])
    venue = clean(item["container-title"][0])
    if not (key and CBF.search(title) and venue and
            (key.startswith(("10.1109/", "10.23919/")) or _venue_matches_ieee(venue))):
        return None
    if re.search(r"^(?:correction|erratum|retraction|withdrawn)\b", title, re.I):
        return None
    parts = item["published"]["date-parts"][0]
    published = date(*((parts + [1, 1])[:3]))
    if not today - timedelta(days=365) <= published <= today:
        return None
    names = [" ".join(x for x in (a.get("given"), a.get("family") or a.get("name")) if x)
             for a in item.get("author", [])]
    return dict(title=title, authors=[n for n in names if n], year=published.year,
                date=published.isoformat()[:{1: 4, 2: 7, 3: 10}[len(parts)]],
                url="https://doi.org/" + key, doi=key, venue=venue,
                venueLabel=_extract_venue_label(venue), abstract=clean(item.get("abstract") or ""),
                citations=0, subjects=[])


def discover(service, today, previous):
    """Overlap daily windows to catch late deposits. Never erase the previous window on failure."""
    papers = {p["doi"]: p for p in previous}
    counts = {}
    params = {"query.title": "control barrier function", "rows": 180,
              "filter": "from-created-date:" + (today - timedelta(days=60)).isoformat(),
              "select": "DOI,title,author,container-title,published,is-referenced-by-count,abstract"}
    message = service.get_json(CROSSREF, params).get("message")
    items = message.get("items") if isinstance(message, dict) else None
    hits = 0
    for item in items if isinstance(items, list) else []:
        try:
            paper = crossref_paper(item, today)
        except (TypeError, AttributeError, KeyError, IndexError, ValueError, OverflowError):
            continue
        if paper:
            hits += 1
            key = paper["doi"]
            if key in papers:
                for field in ("abstract", "authors", "citations"):
                    if not paper[field]:
                        paper[field] = papers[key][field]
            papers[key] = paper
            count = item.get("is-referenced-by-count")
            if valid(count):
                counts[key] = count
    print(f"Crossref: {hits} relevant publication records")
    if not hits:
        return previous, {}, False
    rows = sorted(papers.values(), key=lambda p: (p["date"], p["doi"]), reverse=True)
    return rows[:300], counts, True


def identifiers(row):
    key = doi(row.get("doi"))
    aid, _ = ids(row)
    keys = list(dict.fromkeys(s for s in (key, PREFIX + aid[6:] if aid else "") if s))
    if not keys and (row.get("paperId") or "").startswith("openalex:W"):
        keys.append(row["paperId"])
    return keys


def work_keys(work):
    keys = {doi(work.get("doi"))}
    locations = work.get("locations")
    for loc in locations if isinstance(locations, list) else []:
        if isinstance(loc, dict):
            for field in ("landing_page_url", "pdf_url"):
                match = ARXIV.fullmatch(str(loc.get(field)))
                if match:
                    keys.add(PREFIX + match[1])
    return keys


def openalex_counts(service, pending):
    pending = [key for key in pending if not key.startswith("openalex:")]
    for start in range(0, len(pending), 45):
        if service.blocked or service.calls >= service.budget:
            break
        chunk = pending[start:start + 45]
        response = service.get_json(OPENALEX, {"filter": "doi:" + "|".join(chunk),
                                               "per_page": 100, "select": "doi,cited_by_count,locations"})
        works = response.get("results")
        if not isinstance(works, list):
            continue
        matches = {}
        for work in works:
            if not isinstance(work, dict) or not valid(work.get("cited_by_count")):
                continue
            for key in work_keys(work).intersection(chunk):
                matches.setdefault(key, set()).add(work["cited_by_count"])
        for key, values in matches.items():
            if len(values) == 1:
                yield key, values.pop()


def supplement(data, previous, crossref_counts, service, today, *, force=False, observed=None):
    # Search hits already contain citation counts. Only batch the remaining IDs.
    priority = {}
    observed = observed or {}
    for _, _, related, paper in entries(data):
        for key in identifiers(paper):
            rank = (related, bool(paper.get("citationVerified")))
            priority[key] = min(priority.get(key, rank), rank)
    cache = {key: dict(previous.get(key, {})) for key in priority}

    def age(record):
        return (today - date.fromisoformat(record["checked"])).days

    def save(key, source, count):
        record = cache[key].get(source)
        if force or not record or record["count"] != count or age(record) >= 1:
            cache[key][source] = dict(count=count, checked=today.isoformat())

    for key, count in crossref_counts.items():
        if key in cache:
            save(key, "Crossref", count)
    for key, count in observed.items():
        if key in cache and valid(count):
            save(key, "OpenAlex", count)
    pending = sorted((key for key in priority if key not in observed and (
        force or "OpenAlex" not in cache[key] or age(cache[key]["OpenAlex"]) >= 1)),
                     key=lambda k: (priority[k], cache[k].get("OpenAlex", {}).get("checked", ""), k))
    matched = 0
    for key, count in openalex_counts(service, pending):
        save(key, "OpenAlex", count)
        matched += 1
    print(f"OpenAlex: {matched}/{len(pending)} due identifiers matched")
    for row in data.get("openalex", []):
        current = next((cache[key]["OpenAlex"] for key in identifiers(row)
                        if "OpenAlex" in cache[key]), None)
        if current:
            row.update(citations=current["count"], citationChecked=current["checked"])
    return {key: cache[key] for key in sorted(cache) if cache[key]}


def apply_counts(paper, cache):
    """Select one display metric and expose the independent observations for comparison."""
    observations = {}
    if paper["citationVerified"]:
        observations["Semantic Scholar"] = dict(count=paper["citations"], checked=paper.get("citationChecked"))
    for key in identifiers(paper):
        for source, record in cache.get(key, {}).items():
            observations.setdefault(source, record)
    hit = paper.pop("_oa", None)
    if hit and hit["checked"] >= observations.get("OpenAlex", {}).get("checked", ""):
        observations["OpenAlex"] = hit
    paper["citationSources"] = observations
    paper["citationSource"] = "Semantic Scholar" if paper["citationVerified"] else ""
    # Select one index for display and ranking. Preserve the S2 count in observations.
    if "OpenAlex" in observations:
        source = "OpenAlex"
    elif not paper["citationVerified"] and not paper["citations"] and "Crossref" in observations:
        source = "Crossref"
    else:
        return
    record = observations[source]
    paper.update(citations=record["count"], citationSource=source,
                 citationChecked=record["checked"], citationVerified=True)
