"""Local HTTP interface for the same library used by GitHub Pages."""
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

import requests
from flask import Flask, jsonify, request, send_from_directory

from backend.catalog import build, search_text, select
from backend.fetcher import get_refined_keywords_meta, get_venue_stats, search_real_time
from backend.snapshot import GROUPS, INDEXES, read_snapshot, save_snapshot

REFRESH_LOCK = Lock()
BASE_DIR = Path(__file__).resolve().parents[1]
app = Flask(__name__, static_folder=str(BASE_DIR / "frontend"), static_url_path="")
DATA_FILE = BASE_DIR / "papers_data.json"
PAPERS_CACHE = {"papers": [], "counts": {}}
CACHE_LOADED = False


def load_cache():
    global PAPERS_CACHE, CACHE_LOADED
    try:
        PAPERS_CACHE = build(json.loads(Path(DATA_FILE).read_text(encoding="utf-8-sig")))
        CACHE_LOADED = True
    except (OSError, ValueError, TypeError, KeyError):
        app.logger.exception("Cannot load collection")


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/catalog")
def catalog():
    if not CACHE_LOADED:
        return jsonify(error="No valid collection"), 503
    return jsonify(PAPERS_CACHE)


@app.get("/api/health")
def health():
    cache = PAPERS_CACHE
    return jsonify(status="ok" if CACHE_LOADED else "empty", cache_loaded=CACHE_LOADED,
                   cache_papers=cache["counts"], updated=cache.get("updated"),
                   timestamp=datetime.now(timezone.utc).isoformat())


@app.get("/api/search")
def api_search():
    args = request.args
    source = args.get("source", "all")
    if source not in (*GROUPS, *INDEXES, "published", "openalex", "related", "all"):
        return jsonify(error="Unknown source"), 400
    papers = select(PAPERS_CACHE["papers"], source, args.get("group"), args.get("related") == "1")
    words = args.get("keyword", "").lower().split()
    codes = set(args.getlist("refined"))
    venue = args.get("venue", "").strip().lower()
    filtered = []
    for p in papers:
        if venue and venue not in (p["venueLabel"].lower(), p["venue"].lower(), p["journal"].lower()):
            continue
        if codes and codes.isdisjoint(p["directions"]):
            continue
        if args.get("topic") and args["topic"] != p["topic"]:
            continue
        if args.get("year") and args["year"] != str(p["year"]):
            continue
        if args.get("subject") and args["subject"] not in p["subjects"]:
            continue
        if args.get("target") == "1" and not p["target"]:
            continue
        if words:
            text = search_text(p)
            if not all(word in text for word in words):
                continue
        filtered.append(p)
    fields = ("citations", "date") if args.get("sort") == "citations" else ("date", "citations")
    filtered.sort(key=lambda p: (p[fields[0]], p[fields[1]]), reverse=True)
    limit = min(200, max(1, args.get("limit", 100, type=int)))
    offset = max(0, args.get("offset", 0, type=int))
    return jsonify(total=len(filtered), limit=limit, offset=offset, papers=filtered[offset:offset + limit])


@app.get("/api/search/realtime")
def api_search_realtime():
    keyword = request.args.get("keyword", "").strip()
    codes = request.args.getlist("refined")
    limit = min(100, max(1, request.args.get("max_results", 50, type=int)))
    try:
        results = search_real_time(keyword, codes or ([] if keyword else ["PTC"]), limit)
    except (ValueError, TypeError, AttributeError, KeyError, RuntimeError):
        return jsonify(error="Semantic Scholar unavailable"), 502
    return jsonify(total=len(results), papers=results)


@app.get("/api/keywords")
def api_keywords():
    return jsonify(keywords=get_refined_keywords_meta())


@app.get("/api/venues")
def api_venues():
    counts = Counter(p["venueLabel"] for p in select(PAPERS_CACHE["papers"]))
    return jsonify(venues=[dict(name=k, count=v) for k, v in counts.most_common()])


@app.get("/api/paper/<path:paper_id>")
def api_paper(paper_id):
    for p in PAPERS_CACHE["papers"]:
        if paper_id in p["aliases"]:
            return jsonify(p)
    return jsonify(error="Paper not found"), 404


@app.post("/api/refresh")
def api_refresh():
    global PAPERS_CACHE, CACHE_LOADED
    if not REFRESH_LOCK.acquire(blocking=False):
        return jsonify(error="Refresh in progress"), 409
    try:
        data = read_snapshot(DATA_FILE)
        candidate = build(data)
        save_snapshot(DATA_FILE, data)
        PAPERS_CACHE = candidate
        CACHE_LOADED = True
        return jsonify(status="ok", updated=data["updated"], **candidate["counts"])
    except (requests.RequestException, OSError, ValueError, TypeError, KeyError):
        app.logger.exception("Could not refresh the collection")
        return jsonify(error="Refresh failed, preserving cached data"), 502
    finally:
        REFRESH_LOCK.release()


@app.get("/api/stats")
def api_stats():
    cache = PAPERS_CACHE
    papers = select(cache["papers"])
    years = Counter(p["year"] for p in papers if p["year"])
    # Preserve the original metric. Never sum citation counts from different indexes.
    return jsonify(total_papers=len(papers),
                   total_citations=sum(p["citationSources"].get("Semantic Scholar", {}).get(
                       "count", p["citations"] if not p["citationSource"] else 0) for p in papers),
                   openalex_citations=sum(p["citationSources"].get("OpenAlex", {}).get("count", 0)
                                          for p in papers),
                   citation_coverage=Counter(p["citationSource"] or "unverified" for p in papers),
                   counts=cache["counts"], updated=cache.get("updated"),
                   venue_stats=[dict(venue=k, count=v) for k, v in get_venue_stats(papers)],
                   year_stats=[dict(year=k, count=v) for k, v in sorted(years.items(), reverse=True)])


load_cache()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
