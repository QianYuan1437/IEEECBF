"""Normalize publication and preprint records once for Pages and Flask."""
import re
from collections import Counter, defaultdict

from backend.arxiv import infer_topic
from backend.citation_cache import ids
from backend.fetcher import REFINED_KEYWORDS, _venue_matches_ieee, get_refined_keywords_meta
from backend.supplements import apply_counts
from backend.snapshot import GROUPS, INDEXES, entries, validate


def keys(p):
    arxiv, s2 = ids(p)
    doi = (p.get("doi") or "").lower()
    return [value for value in (arxiv, s2, doi) if value]


def normalize(row):
    aid = row.get("arxivId") or row.get("arxiv_id") or ""
    pid = row.get("paperId") or row.get("paper_id") or ("arxiv:" + aid if aid else row.get("doi"))
    date = row.get("date") or str(row.get("year") or "")
    venue = row.get("venue") or ""
    label = row.get("venueLabel") or venue or ("arXiv" if aid else "Semantic Scholar")
    if label.lower() == "arxiv.org":
        label = "arXiv"
    return dict(paperId=pid, arxivId=aid, doi=row.get("doi") or "", title=row["title"],
                authors=row["authors"], abstract=row["abstract"], url=row["url"],
                date=date, year=row.get("year") or (int(date[:4]) if date[:4].isdigit() else None),
                venue=venue, venueLabel=label, journal=row.get("journal") or "",
                citationChecked=row.get("citationChecked"),
                citations=row["citations"], citationVerified=row.get("citationVerified", False),
                subjects=row.get("subjects", []))


def combine(rows):
    # Prefer publication metadata and keep the most recent preprint link.
    paper = normalize(rows[0][3])
    paper.update(sources=[], aliases=[], authorsIndex=[], conferencesIndex=[],
                 relatedAuthors=[], relatedConferences=[])
    for group, name, related, row in rows:
        p = normalize(row)
        if not related and group not in paper["sources"]:
            paper["sources"].append(group)
        if name:
            field = "related" + group.title() if related else group + "Index"
            if name not in paper[field]:
                paper[field].append(name)
        for key in [p["paperId"], *keys(row)]:
            if key not in paper["aliases"]:
                paper["aliases"].append(key)
        if p["doi"] and not paper["doi"]:
            paper["url"] = p["url"]
        for field in ("abstract", "doi", "journal", "venue", "date", "year"):
            if not paper[field]:
                paper[field] = p[field]
        if p["venue"] and paper["venueLabel"] in ("arXiv", "Unknown", "Semantic Scholar"):
            paper["venueLabel"] = p["venueLabel"]
        if p["arxivId"] and (not paper["arxivId"] or version(p) > version(paper)):
            paper["arxivId"] = p["arxivId"]
        if p["citationVerified"] or (not paper["citationVerified"] and p["citations"] > paper["citations"]):
            paper.update(citations=p["citations"], citationVerified=p["citationVerified"],
                         citationChecked=p["citationChecked"])
        paper["subjects"] = list(dict.fromkeys(paper["subjects"] + p["subjects"]))
    text = (paper["title"] + " " + paper["abstract"]).lower()
    paper["directions"] = [k for k, v in REFINED_KEYWORDS.items() if any(t in text for t in v["terms"])]
    paper["topic"] = infer_topic(paper["title"], paper["abstract"])[0]
    paper["target"] = _venue_matches_ieee(paper["venue"], paper["journal"])
    return paper


def version(p):
    match = re.search(r"v(\d+)$", p["arxivId"], re.I)
    return int(match[1]) if match else 0


def build(data):
    validate(data)
    # Union aliases before grouping so a later record can bridge two earlier ones.
    parent = {}

    def find(k):
        parent.setdefault(k, k)
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for _, _, _, row in entries(data):
        first, *others = keys(row)
        for alias in others:
            parent[find(alias)] = find(first)
    # Link a publication to a preprint missing a DOI only when the entire
    # author list, title and year match one unambiguous bibliographic record.
    publication_ids = defaultdict(set)
    preprints = defaultdict(set)
    for source, _, _, row in entries(data):
        if not row.get("year") or not row["authors"]:
            continue
        signature = (" ".join(row["title"].casefold().split()), row["year"],
                     tuple(name.casefold().strip() for name in row["authors"]))
        if source == "published":
            publication_ids[signature].add(find(keys(row)[0]))
        elif ids(row)[0] and not row.get("doi"):
            preprints[signature].add(find(keys(row)[0]))
    for signature, publications in publication_ids.items():
        candidates = preprints[signature]
        if len(publications) == len(candidates) == 1:
            parent[find(next(iter(candidates)))] = find(next(iter(publications)))
    grouped = {}
    for entry in entries(data):
        grouped.setdefault(find(keys(entry[3])[0]), []).append(entry)
    papers = [combine(rows) for rows in grouped.values()]
    for paper in papers:
        apply_counts(paper, data.get("supplementalCitations", {}))
    counts = Counter(source for p in papers for source in p["sources"])
    counts["all"] = sum(bool(p["sources"]) for p in papers)
    counts["related"] = len(papers) - counts["all"]
    return dict(updated=data["updated"], papers=papers, counts=counts,
                fallback=data.get("fallback", []), keywords=get_refined_keywords_meta(),
                **{group: [item[0] for item in data[group]] for group in INDEXES})


def select(papers, source="all", group="", related=False):
    if source in INDEXES:
        field = "related" + source.title() if related else source + "Index"
        return [p for p in papers if p[field] and (not group or group in p[field])]
    if source == "related":
        return [p for p in papers if not p["sources"]]
    if source in (*GROUPS, "published"):
        return [p for p in papers if source in p["sources"]]
    return [p for p in papers if p["sources"]]


def search_text(p):
    return " ".join([p["title"], *p["authors"], p["abstract"], p["venueLabel"],
                     p["venue"], p["journal"], p["arxivId"], p["doi"], *p["subjects"],
                     *p["aliases"]]).lower()
