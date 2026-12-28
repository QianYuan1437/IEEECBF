"""Read the combined IEEECBF collection."""

import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import requests

URL = "https://raw.githubusercontent.com/QianYuan1437/IEEECBF/main/papers_data.json"
GROUPS = ("latest", "high_cited", "arxiv", "high_citation")
INDEXES = ("authors", "conferences")


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Missing snapshot timestamp")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Snapshot time must include timezone")
    return result


def validate_paper(paper):
    if not isinstance(paper, dict):
        raise ValueError("Invalid paper")
    for key in ("title", "url", "abstract"):
        if not isinstance(paper.get(key), str):
            raise ValueError(f"Invalid paper field: {key}")
    if not paper["title"].strip():
        raise ValueError("Missing title")
    link = urlsplit(paper["url"])
    if link.scheme not in ("https", "http") or not link.hostname:
        raise ValueError("Invalid paper link")
    authors = paper.get("authors")
    if not isinstance(authors, list) or not all(isinstance(a, str) for a in authors):
        raise ValueError("Invalid authors")
    if "citations" in paper and (type(paper["citations"]) is not int or paper["citations"] < 0):
        raise ValueError("Invalid citation count")
    if paper.get("year") is not None and type(paper["year"]) is not int:
        raise ValueError("Invalid year")
    for key in ("paperId", "paper_id", "arxivId", "arxiv_id", "doi", "venueLabel", "venue", "journal", "date"):
        if paper.get(key) is not None and not isinstance(paper[key], str):
            raise ValueError(f"Invalid paper field: {key}")
    if not isinstance(paper.get("subjects", []), list) or not all(
            isinstance(x, str) for x in paper.get("subjects", [])):
        raise ValueError("Invalid subjects")
    if not any(paper.get(k) for k in ("paperId", "paper_id", "arxivId", "arxiv_id", "doi")):
        raise ValueError("Missing paper ID")


def entries(data):
    for group in (*GROUPS, "published", "openalex"):
        for row in data.get(group, []):
            yield group, "", False, row
    for group in INDEXES:
        for name, primary, related in data[group]:
            for row in primary:
                yield group, name, False, row
            for row in related:
                yield group, name, True, row


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a snapshot object")
    timestamp(data.get("updated"))
    if not isinstance(data.get("fallback", []), list) or not all(
            isinstance(v, str) for v in data.get("fallback", [])):
        raise ValueError("Invalid fallback groups")
    if not isinstance(data.get("published", []), list):
        raise ValueError("Invalid publication list")
    if not isinstance(data.get("openalex", []), list):
        raise ValueError("Invalid OpenAlex list")
    extra = data.get("supplementalCitations", {})
    if not isinstance(extra, dict):
        raise ValueError("Invalid citation cache")
    for sources in extra.values():
        if not isinstance(sources, dict):
            raise ValueError("Invalid citation sources")
        for name, record in sources.items():
            if (name not in ("OpenAlex", "Crossref") or not isinstance(record, dict)
                    or type(record.get("count")) is not int or record["count"] < 0
                    or not isinstance(record.get("checked"), str)):
                raise ValueError("Invalid supplemental count")
            date.fromisoformat(record["checked"])
    for group in GROUPS + INDEXES:
        if not isinstance(data.get(group), list) or not data[group]:
            raise ValueError(f"Missing or empty {group}")
    for group in INDEXES:
        for item in data[group]:
            if not (isinstance(item, (list, tuple)) and len(item) == 3
                    and isinstance(item[0], str) and item[0].strip()
                    and isinstance(item[1], list) and item[1] and isinstance(item[2], list)):
                raise ValueError(f"Malformed {group} entry")
    for group, _, _, paper in entries(data):
        validate_paper(paper)
        if "citationVerified" in paper and type(paper["citationVerified"]) is not bool:
            raise ValueError("Invalid verification state")
        if group == "openalex":
            if not ("citations" in paper and paper.get("citationSource") == "OpenAlex" and paper.get("citationVerified")
                    and isinstance(paper.get("citationChecked"), str)
                    and isinstance(paper.get("topics"), list) and paper["topics"]
                    and all(t in ("ptc", "high") for t in paper["topics"])
                    and (paper.get("paperId") or "").startswith("openalex:W")):
                raise ValueError("Invalid OpenAlex paper")
            date.fromisoformat(paper["citationChecked"])
        if group == "published" and not paper.get("doi"):
            raise ValueError("Missing publication DOI")
        if group == "arxiv" and (not paper.get("arxivId") or "subjects" not in paper):
            raise ValueError("Missing arXiv fields")
        if group in ("latest", "high_cited", "arxiv") and not isinstance(paper.get("venueLabel"), str):
            raise ValueError("Invalid venue label")
        if "citations" in paper and paper["citations"] < {"high_cited": 30, "high_citation": 100}.get(group, 0):
            raise ValueError(f"Below citation threshold in {group}")


def read_snapshot(cache_path, source=None):
    if source is None:
        response = requests.get(URL, timeout=45)
        response.raise_for_status()
        data = response.json()
    else:
        data = json.loads(Path(source).read_text(encoding="utf-8-sig"))

    validate(data)
    updated = timestamp(data["updated"])
    cache_path = Path(cache_path)
    if cache_path.exists():
        old = json.loads(cache_path.read_text(encoding="utf-8-sig"))
        if all(old.get(k) == v for k, v in data.items() if k != "updated"):
            # Re-rendering a new template must not manufacture a data update.
            if old.get("updated"):
                return old
        if old.get("updated") and updated < timestamp(old["updated"]):
            raise ValueError("Refusing to roll back the published snapshot")

    age = datetime.now(timezone.utc) - updated
    if not timedelta(minutes=-15) <= age <= timedelta(days=3):
        raise ValueError("Stale or future-dated upstream snapshot")
    return data


def write_if_changed(path, text):
    path = Path(path)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        tmp = Path(temp.name)
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save_snapshot(path, data):
    write_if_changed(path, json.dumps(data, ensure_ascii=False, indent=2))
