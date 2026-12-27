"""Read the IEEE projection created by ArxivCBF's single daily collection."""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import requests

URL = "https://raw.githubusercontent.com/QianYuan1437/ArxivCBF/main/docs/ieee_data.json"
GROUPS = ("latest", "high_cited", "arxiv")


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
    for key in ("title", "url", "venueLabel", "abstract"):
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
    if type(paper.get("citations")) is not int or paper["citations"] < 0:
        raise ValueError("Invalid citation count")
    if paper.get("year") is not None and type(paper["year"]) is not int:
        raise ValueError("Invalid year")
    for key in ("paperId", "venue", "journal", "date"):
        if paper.get(key) is not None and not isinstance(paper[key], str):
            raise ValueError(f"Invalid paper field: {key}")


def read_snapshot(cache_path, source=None):
    if source is None:
        response = requests.get(URL, timeout=45)
        response.raise_for_status()
        data = response.json()
    else:
        data = json.loads(Path(source).read_text(encoding="utf-8-sig"))

    if not isinstance(data, dict):
        raise ValueError("Expected a snapshot object")
    updated = timestamp(data.get("updated"))
    for group in GROUPS:
        papers = data.get(group)
        if not isinstance(papers, list) or not papers:
            raise ValueError(f"Missing or empty {group}")
        for paper in papers:
            validate_paper(paper)

    cache_path = Path(cache_path)
    if cache_path.exists():
        old = json.loads(cache_path.read_text(encoding="utf-8-sig"))
        if all(old.get(k) == data[k] for k in GROUPS):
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
