import json
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from backend import app, catalog, daily
from backend.snapshot import entries, validate
from fetch_papers import render


class LibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.raw = json.loads((cls.root / "papers_data.json").read_text(encoding="utf-8"))
        cls.catalog = catalog.build(cls.raw)
        cls.client = app.app.test_client()

    def test_disjoint_main_and_related(self):
        papers = self.catalog["papers"]
        primary = catalog.select(papers)
        related = catalog.select(papers, "related")
        self.assertEqual(len(primary) + len(related), len(papers))
        self.assertTrue(all(p["relatedAuthors"] or p["relatedConferences"] for p in related))
        stats = self.client.get("/api/stats").json
        self.assertEqual(stats["total_papers"], len(primary))
        for field, provider in (("total_citations", "Semantic Scholar"), ("openalex_citations", "OpenAlex")):
            self.assertEqual(stats[field], sum(p["citationSources"].get(provider, {}).get("count", 0)
                                               for p in primary))
        self.assertEqual(sum(v["count"] for v in self.client.get("/api/venues").json["venues"]),
                         len(primary))
        seen = set()
        for p in papers:
            self.assertTrue(seen.isdisjoint(p["aliases"]))
            seen.update(p["aliases"])
        for _, _, _, p in entries(self.raw):
            self.assertTrue(set(catalog.keys(p)) <= seen)

    def test_bridge_merges_versions_in_either_order(self):
        row = dict(title="Test", abstract="", authors=["A"], url="https://example.org",
                   venueLabel="TAC", citations=120, paperId="s2")
        v1 = dict(row, paperId="arxiv:1234.56789v1", arxivId="1234.56789v1", subjects=["cs.RO"])
        bridge = dict(row, arxivId="1234.56789v3", doi="10.1/CBF")
        raw = dict(updated=self.raw["updated"], latest=[row], high_cited=[dict(row, paperId="B", doi="10.1/cbf")],
                   high_citation=[bridge], arxiv=[v1], authors=[["A", [v1], []]],
                   conferences=[["CDC", [bridge], []]])
        papers = catalog.build(raw)["papers"]
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0]["arxivId"], "1234.56789v3")
        self.assertEqual(papers[0]["subjects"], ["cs.RO"])
        self.assertEqual(len(papers[0]["sources"]), 6)

    def test_pagination_filter_and_alias_lookup(self):
        p = self.raw["arxiv"][0]
        query = dict(source="arxiv", keyword=p["arxivId"], offset="-2", limit="100000")
        result = self.client.get("/api/search", query_string=query).json
        self.assertEqual((result["offset"], result["limit"], result["total"]), (0, 200, 1))
        paper = self.client.get("/api/paper/" + p["paperId"]).json
        self.assertEqual(result["papers"][0], paper)
        self.assertEqual(self.client.get("/api/search?source=invalid").status_code, 400)
        group = self.raw["authors"][0][0]
        rows = self.client.get("/api/search", query_string=dict(source="authors", group=group)).json
        self.assertTrue(rows["papers"])
        self.assertTrue(all(group in p["authorsIndex"] for p in rows["papers"]))

    def test_unverified_zero_and_script_tag(self):
        data = deepcopy(self.raw)
        paper = data["arxiv"][0]
        paper.update(title="</script><script>alert(1)</script>", citations=0)
        daily.mark_verified(data, {})
        self.assertFalse(paper["citationVerified"])
        aid, _ = daily.citations.ids(paper)
        daily.mark_verified(data, {aid: {"count": 0}})
        self.assertTrue(paper["citationVerified"])
        self.assertNotIn(paper["title"], render(data))

    @patch("backend.daily.oa.discover", return_value=([], {}, []))
    @patch("backend.daily.supplements.supplement")
    @patch("backend.daily.supplements.discover")
    @patch("backend.daily.citations.synchronize")
    @patch("backend.daily.collect")
    def test_no_timestamp_churn_and_below_threshold_rejected(self, collect, sync, discover, supplement, oa_discover):
        cache = json.loads((self.root / "citations.json").read_text(encoding="utf-8"))
        sync.return_value = cache
        data = deepcopy(self.raw)
        data.setdefault("published", [])
        data.setdefault("supplementalCitations", {})
        data["fallback"] = []
        data["openalex"] = []
        daily.mark_verified(data, cache)
        before = deepcopy(data)
        discover.return_value = data["published"], {}, True
        supplement.return_value = data["supplementalCitations"]
        data.pop("updated")
        collect.return_value = data
        refreshed, _ = daily.refresh(before, cache, datetime.now(timezone.utc))
        self.assertEqual(refreshed, before)
        data["high_cited"][0]["citations"] = 0
        with self.assertRaises(ValueError):
            validate(dict(data, updated=self.raw["updated"]))

    @patch("backend.fetcher.search_s2", return_value=None)
    def test_realtime_failure_is_not_empty_success(self, search):
        self.assertEqual(self.client.get("/api/search/realtime?keyword=robot").status_code, 502)
