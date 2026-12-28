"""Bounded title/abstract searches for the three CBF collections."""
import re
from datetime import date

from backend.services import Service
from backend.fetcher import _extract_venue_label, _venue_matches_ieee, _get_refined_terms, _match_refined_keyword
from backend.supplements import OPENALEX, PREFIX, clean, doi, identifiers, work_keys, valid

FIELDS = ("id,doi,title,publication_date,cited_by_count,authorships,primary_location,"
          "locations,abstract_inverted_index")
QUERIES = {
    "ptc": ('"control barrier function" AND ("prescribed time" OR "predefined time")', 2),
    "high": ('"control barrier function"', 6),
}
CBF = re.compile(r"\bcontrol[\s-]+barrier[\s-]+functions?\b", re.I)
PTC = re.compile(r"\bpre[\s-]?(?:scribed|defined)[\s-]+time\b", re.I)
CONTROL_CONTEXT = re.compile(
    r"\b(?:cbfs?|controllers?|safety|safe|robot\w*|vehicle\w*|dynamical|lyapunov|trajectory|"
    r"quadratic program\w*|constraint\w*|invariance|autonomous|collision|nonlinear|"
    r"control systems?|power systems?|frequency regulation|stochastic|optimal control|disturbance rejection)\b", re.I)
DASHES = str.maketrans("‐‑‒–—−", "------")


def abstract(index):
    """Restore the ordered tokens, including repeated terms, before phrase matching."""
    if not isinstance(index, dict):
        return ""
    tokens = {}
    for word, positions in index.items():
        if not isinstance(word, str) or not isinstance(positions, list):
            continue
        for pos in positions:
            if type(pos) is int and 0 <= pos < 10000:
                tokens[pos] = word
    return clean(" ".join(tokens[pos] for pos in sorted(tokens)))


def parse(work, topic, today):
    wid = work["id"].rsplit("/", 1)[-1]
    cited = work["cited_by_count"]
    if not re.fullmatch(r"W[0-9]+", wid) or not valid(cited) or work.get("is_retracted"):
        return None
    published = date.fromisoformat(work["publication_date"])
    title = clean(work["title"])
    summary = abstract(work.get("abstract_inverted_index"))
    text = (title + " " + summary).translate(DASHES)
    if not title or published > today or not CBF.search(text):
        return None
    if not (CBF.match(text) or CONTROL_CONTEXT.search(text) or PTC.search(text)):
        return None
    if topic == "ptc" and not PTC.search(text):
        return None
    key = doi(work.get("doi"))
    arxiv = sorted(k[len(PREFIX):] for k in work_keys(work) if k.startswith(PREFIX))
    aid = arxiv[0] if len(arxiv) == 1 else ""
    source = (work.get("primary_location") or {}).get("source") or {}
    venue = clean(source.get("display_name") or "")
    target = key.startswith(("10.1109/", "10.23919/")) or _venue_matches_ieee(venue)
    if topic == "high" and (cited < 30 or (not target and cited < 100)):
        return None
    authors = [clean((a.get("author") or {}).get("display_name") or "")
               for a in work.get("authorships", []) if isinstance(a, dict)]
    url = "https://doi.org/" + key if key else "https://openalex.org/" + wid
    return dict(paperId="openalex:" + wid, title=title, authors=[a for a in authors if a],
                year=published.year, date=published.isoformat(), doi=key, arxivId=aid,
                url=url, venue=venue, venueLabel=_extract_venue_label(venue) if venue else "OpenAlex",
                abstract=summary, subjects=[], citations=cited, citationChecked=today.isoformat(),
                citationVerified=True, citationSource="OpenAlex", topics=[topic])


def search(service, topic, today):
    query, pages = QUERIES[topic]
    filters = "title_and_abstract.search:" + query + ",is_retracted:false"
    if topic == "high":
        filters += ",cited_by_count:>29"
    rows = {}
    complete = False
    for page in range(1, pages + 1):
        result = service.get_json(OPENALEX, dict(filter=filters, sort="cited_by_count:desc",
                                                per_page=100, page=page, select=FIELDS))
        items = result.get("results")
        meta = result.get("meta")
        if not isinstance(items, list) or not items or not isinstance(meta, dict):
            break
        for item in items:
            try:
                paper = parse(item, topic, today)
            except (TypeError, ValueError, AttributeError, KeyError, IndexError):
                continue
            if paper:
                rows[paper["paperId"]] = paper
        if meta.get("timed_out") or not valid(meta.get("count")):
            break
        if (page - 1) * 100 + len(items) >= meta["count"]:
            complete = bool(rows)
            break
        if len(items) < 100:
            break
    return rows, complete


def discover(service, today, previous):
    """Recover only missing sections. Do not stamp cached hits as newly checked."""
    papers, observed, fallback = {}, {}, []
    for topic in QUERIES:
        fresh, complete = search(service, topic, today)
        print(f"OpenAlex {topic}: {len(fresh)} matches, complete={complete}")
        for paper in fresh.values():
            for key in identifiers(paper):
                observed[key] = paper["citations"]
        if not complete:
            fallback.append("OpenAlex " + topic)
            for old in previous:
                if topic in old["topics"]:
                    fresh.setdefault(old["paperId"], dict(old, topics=[topic]))
        for pid, paper in fresh.items():
            if pid in papers:
                existing = papers[pid]
                paper = dict(max([existing, paper], key=lambda p: p["citationChecked"]),
                             topics=existing["topics"] + [topic])
            papers[pid] = paper
    return [papers[pid] for pid in sorted(papers)], observed, fallback


def search_real_time(keyword, codes, limit, today):
    """One bounded OpenAlex query for the local interactive search."""
    terms = _get_refined_terms(codes)
    phrase = " ".join(re.findall(r"\w+", keyword))[:180].strip()
    if keyword and not phrase:
        return []
    query = '"control barrier function"'
    if phrase:
        query += f' AND "{phrase}"'
    elif terms:
        query += " AND (" + " OR ".join(f'"{term}"' for term in terms) + ")"
    payload = Service("OpenAlex", 2).get_json(OPENALEX, {
        "filter": f"title_and_abstract.search:{query},is_retracted:false",
        "per_page": 100, "select": FIELDS,
    })
    if not isinstance(payload.get("results"), list):
        raise ValueError("Invalid search response")
    results = {}
    for item in payload["results"]:
        try:
            paper = parse(item, "live", today)
        except (TypeError, ValueError, AttributeError, KeyError, IndexError):
            continue
        if not paper or not _match_refined_keyword(paper["title"], paper["abstract"], terms):
            continue
        paper.pop("topics")
        paper["citationSources"] = {"OpenAlex": dict(count=paper["citations"], checked=paper["citationChecked"])}
        results[paper["doi"] or paper["paperId"]] = paper
        if len(results) >= limit:
            break
    return list(results.values())
