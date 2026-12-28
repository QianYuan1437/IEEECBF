import re
import time
from collections import defaultdict
from xml.etree import ElementTree as ET

import requests

ARXIV_API = "https://export.arxiv.org/api/query"
_last_arxiv = 0


def arxiv_request(params):
    global _last_arxiv
    time.sleep(max(0, 3.1 - (time.monotonic() - _last_arxiv)))
    _last_arxiv = time.monotonic()
    return requests.get(ARXIV_API, params=params, timeout=30)


CBF_KEYWORDS = (
    "control barrier function",
    "control barrier functions",
    "cbf",
)

TOPIC_RULES = [
    ("biomedical", "Biomedical", ("blood-brain barrier", "epithelial", "podocyte", "microbiota", "duodenum", "barrier permeability")),
    ("robotics", "Robotics", ("robot", "robotic", "manipulator", "drone", "quadruped", "mobile robot", "bipedal", "surface vehicle", "surface vessel", "autonomous")),
    ("mpc", "MPC/Planning", ("model predictive control", "mpc", "trajectory", "planning", "optimization", "obstacle")),
    ("learning", "Learning", ("neural", "fuzzy", "learning", "reinforcement", "adaptive")),
    ("theory", "Theory", ("lyapunov", "stability", "invariance", "robustness", "certificate", "proof")),
]

CONFERENCE_ALIASES = {
    "IROS": (" iros ", "ieee/rsj international conference on intelligent robots and systems"),
    "ICRA": (" icra ", "ieee international conference on robotics and automation"),
    "CDC": (" cdc ", "conference on decision and control"),
    "ACC": (" acc ", "american control conference"),
    "RSS": (" rss ", "robotics: science and systems"),
    "CoRL": (" corl ", "conference on robot learning"),
    "RAL": (" robotics and automation letters ", " ra-l "),
    "TRO": (" transactions on robotics ",),
    "TAC": (" transactions on automatic control ",),
}

VENUE_ORDER = ["IROS", "ICRA", "RSS", "CoRL", "CDC", "ACC", "RAL", "TRO", "TAC"]


def infer_topic(title="", abstract=""):
    text = f"{title} {abstract}".lower()
    for key, label, keywords in TOPIC_RULES:
        if any(word in text for word in keywords):
            return key, label
    return "other", "Other"


def _is_robotics_related(title="", abstract="", subjects=None, extra_text=""):
    text = f"{title} {abstract} {extra_text}".lower()
    robotics_keywords = TOPIC_RULES[1][2]
    if any(word in text for word in robotics_keywords):
        return True
    subjects = subjects or []
    return any(s in {"cs.RO"} for s in subjects)


def _normalize_arxiv_id(arxiv_id):
    if not arxiv_id:
        return ""
    return re.sub(r"v[0-9]+$", "", arxiv_id, flags=re.I)


def _extract_year(text, fallback=""):
    m = re.search(r"(19|20)\d{2}", text or "")
    if m:
        return m.group(0)
    return str(fallback)[:4]


def _infer_venue(journal_ref="", comment="", title=""):
    haystack = f" {journal_ref} {comment} {title} ".lower()
    for abbr, needles in CONFERENCE_ALIASES.items():
        if any(n in haystack for n in needles):
            return abbr
    return ""


def _is_cbf_related(title="", abstract=""):
    text = f"{title} {abstract}".lower()
    return any(keyword in text for keyword in CBF_KEYWORDS)


def fetch_cbf_feed(max_results=350):
    params = {
        "search_query": 'all:"control barrier function"',
        "start": 0,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }

    for attempt in range(3):
        try:
            response = arxiv_request(params)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            if root.findall("{http://www.w3.org/2005/Atom}entry"):
                return root
        except (requests.RequestException, ET.ParseError) as exc:
            print(f"::warning::arXiv feed attempt {attempt+1}: {exc}")
        if attempt < 2:
            time.sleep(5 * (attempt + 1))
    return None


def latest_from_feed(root, max_results=50):
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "arxiv": "http://arxiv.org/schemas/atom",
    }
    papers = []
    for entry in root.findall("atom:entry", ns)[:max_results]:
        arxiv_id = entry.find("atom:id", ns).text.split("/abs/")[-1]
        title = entry.find("atom:title", ns).text.strip()
        abstract = entry.find("atom:summary", ns).text.strip()
        if not _is_cbf_related(title, abstract):
            continue
        primary = entry.find("arxiv:primary_category", ns)
        primary_term = primary.get("term") if primary is not None else ""
        all_terms = [c.get("term") for c in entry.findall("atom:category", ns) if c.get("term")]
        subjects = []
        if primary_term:
            subjects.append(primary_term)
        subjects.extend([t for t in all_terms if t != primary_term])
        papers.append(
            {
                "title": title,
                "authors": [a.find("atom:name", ns).text for a in entry.findall("atom:author", ns)],
                "date": entry.find("atom:published", ns).text[:10],
                "arxiv_id": arxiv_id,
                "url": f"https://arxiv.org/abs/{arxiv_id}",
                "abstract": abstract,
                "subjects": subjects,
            }
        )
    return papers


def fetch_conference_papers(root, per_group_extra=45):
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "arxiv": "http://arxiv.org/schemas/atom",
    }

    def _parse_entry(entry):
        arxiv_id = entry.find("atom:id", ns).text.split("/abs/")[-1]
        title = entry.find("atom:title", ns).text.strip()
        abstract = entry.find("atom:summary", ns).text.strip()
        journal_ref = (entry.find("arxiv:journal_ref", ns).text or "") if entry.find("arxiv:journal_ref", ns) is not None else ""
        comment = (entry.find("arxiv:comment", ns).text or "") if entry.find("arxiv:comment", ns) is not None else ""
        venue = _infer_venue(journal_ref=journal_ref, comment=comment, title=title)
        if not venue:
            return None
        primary = entry.find("arxiv:primary_category", ns)
        primary_term = primary.get("term") if primary is not None else ""
        all_terms = [c.get("term") for c in entry.findall("atom:category", ns) if c.get("term")]
        subjects = []
        if primary_term:
            subjects.append(primary_term)
        subjects.extend([t for t in all_terms if t != primary_term])
        date = entry.find("atom:published", ns).text[:10]
        return {
            "title": title,
            "authors": [a.find("atom:name", ns).text for a in entry.findall("atom:author", ns)],
            "date": date,
            "arxiv_id": arxiv_id,
            "url": f"https://arxiv.org/abs/{arxiv_id}",
            "abstract": abstract,
            "subjects": subjects,
            "venue": venue,
            "venue_year": _extract_year(f"{journal_ref} {comment}", fallback=date),
            "is_cbf": _is_cbf_related(title, abstract),
            "is_robotics": _is_robotics_related(title=title, abstract=abstract, subjects=subjects, extra_text=f"{journal_ref} {comment}"),
        }

    # Seed venues from the same Atom response as the two preprint views.
    papers = []
    seen = set()
    cbf_groups = set()
    for entry in root.findall("atom:entry", ns):
        parsed = _parse_entry(entry)
        if not parsed or not parsed["is_cbf"]:
            continue
        key = _normalize_arxiv_id(parsed["arxiv_id"])
        if key in seen:
            continue
        seen.add(key)
        papers.append(parsed)
        cbf_groups.add((parsed["venue"], parsed["venue_year"]))

    # For each discovered venue-year, additionally collect non-CBF papers.
    for venue, year in sorted(cbf_groups):
        q = f'all:"{venue}" AND all:"{year}"'
        params = {
            "search_query": q,
            "start": 0,
            "max_results": per_group_extra,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
        try:
            resp = arxiv_request(params)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
        except Exception:
            continue

        for entry in root.findall("atom:entry", ns):
            parsed = _parse_entry(entry)
            if not parsed:
                continue
            if parsed["venue"] != venue or parsed["venue_year"] != year:
                continue
            if (not parsed["is_cbf"]) and (not parsed.get("is_robotics", False)):
                continue
            key = _normalize_arxiv_id(parsed["arxiv_id"])
            if key in seen:
                continue
            seen.add(key)
            papers.append(parsed)
        time.sleep(0.2)

    return papers


def build_conference_groups(conference_papers):
    groups = defaultdict(lambda: {"cbf": [], "other": []})
    for p in conference_papers:
        venue = p.get("venue", "")
        year = p.get("venue_year", "")
        if not venue or not year:
            continue
        key = f"{venue} {year}"
        if p.get("is_cbf", False):
            groups[key]["cbf"].append(p)
        else:
            groups[key]["other"].append(p)

    for k in groups:
        groups[k]["cbf"].sort(key=lambda x: x.get("date", ""), reverse=True)
        groups[k]["other"].sort(key=lambda x: x.get("date", ""), reverse=True)

    def _group_sort_key(name):
        parts = name.rsplit(" ", 1)
        if len(parts) != 2:
            return (999, 0, name)
        venue, year = parts[0], parts[1]
        try:
            y = int(year)
        except Exception:
            y = 0
        venue_rank = VENUE_ORDER.index(venue) if venue in VENUE_ORDER else 999
        return (venue_rank, -y, name)

    items = sorted(groups.items(), key=lambda x: _group_sort_key(x[0]))
    return [(name, payload["cbf"], payload["other"]) for name, payload in items]


def build_authors(high_citation, latest, previous):
    author_cbf = defaultdict(list)
    seen = set()

    # Build author rank from CBF papers, prioritizing latest arXiv feed.
    for p in latest + high_citation:
        if not _is_cbf_related(p.get("title", ""), p.get("abstract", "")):
            continue
        key = p.get("paper_id") or p.get("arxiv_id") or p.get("title")
        if key in seen:
            continue
        seen.add(key)
        for author in p.get("authors", []):
            author_cbf[author].append(p)

    sorted_authors = sorted(author_cbf.items(), key=lambda x: len(x[1]), reverse=True)[:30]

    result = []
    for name, seed_cbf in sorted_authors:
        cbf_from_author, non_cbf = previous.get(name, ([], []))
        combined = list(seed_cbf)
        known = {p.get("paper_id") or p.get("arxiv_id") or p.get("title") for p in combined}
        for p in cbf_from_author:
            k = p.get("paper_id") or p.get("arxiv_id") or p.get("title")
            if k not in known:
                combined.append(p)
                known.add(k)

        combined.sort(key=lambda x: x.get("date") or str(x.get("year", "")), reverse=True)
        result.append((name, combined, non_cbf))

    return result
