"""Normalize publication and preprint records once for Pages and Flask."""
import re
import unicodedata
from collections import Counter, defaultdict

from backend.arxiv import infer_topic
from backend.openalex import PTC, DASHES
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
    is_openalex = row.get("citationSource") == "OpenAlex"
    return dict(paperId=pid, arxivId=aid, doi=row.get("doi") or "", title=row["title"],
                authors=row["authors"], abstract=row["abstract"], url=row["url"],
                date=date, year=row.get("year") or (int(date[:4]) if date[:4].isdigit() else None),
                venue=venue, venueLabel=label, journal=row.get("journal") or "",
                citationChecked=None if is_openalex else row.get("citationChecked"),
                citations=0 if is_openalex else row["citations"],
                citationVerified=not is_openalex and row.get("citationVerified", False),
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
        if group == "openalex":
            paper["openalexId"] = row["paperId"]
            paper["_oa"] = dict(count=row["citations"], checked=row["citationChecked"])
            if "ptc" in row["topics"] and "latest" not in paper["sources"]:
                paper["sources"].append("latest")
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
    if "PTC" not in paper["directions"] and ("latest" in paper["sources"] or PTC.search(text.translate(DASHES))):
        paper["directions"].append("PTC")
    paper["topic"] = infer_topic(paper["title"], paper["abstract"])[0]
    paper["target"] = _venue_matches_ieee(paper["venue"], paper["journal"])
    return paper


def version(p):
    match = re.search(r"v(\d+)$", p["arxivId"], re.I)
    return int(match[1]) if match else 0


def bibliographic_key(row):
    title = re.sub(r"\W", "", row["title"].casefold())
    if len(title) < 24 or not row["authors"] or not row.get("year"):
        return None
    authors = []
    for name in row["authors"]:
        words = re.findall(r"\w+", unicodedata.normalize("NFKD", name.casefold())
                           .encode("ascii", "ignore").decode())
        if len(words) < 2:
            return None
        authors.append((words[0][0], words[-1]))
    return title, tuple(authors)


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
    # Some old S2 records have neither DOI nor arXiv ID. Match only one
    # publication and one unlinked record per signature, never two DOIs.
    groups = defaultdict(list)
    for _, _, _, row in entries(data):
        groups[find(keys(row)[0])].append(row)
    candidates = defaultdict(set)
    for root, rows in groups.items():
        for row in rows:
            signature = bibliographic_key(row)
            if signature:
                candidates[signature].add(root)
    for roots in candidates.values():
        if len(roots) != 2:
            continue
        a, b = sorted(roots)
        if find(a) != a or find(b) != b:
            continue
        doi_a = any(p.get("doi") for p in groups[a])
        doi_b = any(p.get("doi") for p in groups[b])
        if doi_a == doi_b:
            continue
        aids = {ids(p)[0] for p in groups[a] + groups[b]} - {""}
        if len(aids) > 1:
            continue
        if any(abs(x["year"] - y["year"]) <= 1 and bibliographic_key(x) == bibliographic_key(y)
               for x in groups[a] for y in groups[b] if x.get("year") and y.get("year")
               and bibliographic_key(x)):
            parent[a] = b
    grouped = {}
    for entry in entries(data):
        grouped.setdefault(find(keys(entry[3])[0]), []).append(entry)
    papers = [combine(rows) for rows in grouped.values()]
    for paper in papers:
        apply_counts(paper, data.get("supplementalCitations", {}))
        sources = paper["sources"]
        if not sources:
            continue
        for group, threshold in (("high_cited", 30), ("high_citation", 100)):
            if paper["citations"] < threshold:
                if group in sources:
                    sources.remove(group)
            elif group not in sources and "openalex" in sources:
                if group == "high_citation" or paper["target"] or paper["doi"].lower().startswith(("10.1109/", "10.23919/")):
                    sources.append(group)
        if not sources:
            sources.append("archive")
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
    if source in (*GROUPS, "published", "openalex"):
        return [p for p in papers if source in p["sources"]]
    return [p for p in papers if p["sources"]]


def search_text(p):
    return " ".join([p["title"], *p["authors"], p["abstract"], p["venueLabel"],
                     p["venue"], p["journal"], p["arxivId"], p["doi"], *p["subjects"],
                     *p["aliases"]]).lower()
