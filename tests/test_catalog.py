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
        self.assertEqual(stats["total_citations"], sum(p["citations"] for p in primary))
        self.assertEqual(stats["openalex_citations"], sum(
            p["citationSources"].get("OpenAlex", {}).get("count", 0) for p in primary))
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
                   venueLabel="TAC", citations=120, paperId="existing")
        v1 = dict(row, paperId="arxiv:1234.56789v1", arxivId="1234.56789v1", subjects=["cs.RO"])
        bridge = dict(row, arxivId="1234.56789v3", doi="10.1/CBF")
        raw = dict(updated=self.raw["updated"],
                   supplementalCitations={"10.48550/arxiv.1234.56789": {
                       "OpenAlex": {"count": 120, "checked": "2026-12-01"}}},
                   latest=[row], high_cited=[dict(row, paperId="B", doi="10.1/cbf")],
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
        self.assertNotIn(paper["title"], render(data))
        from backend.supplements import apply_counts, identifiers
        apply_counts(paper, {})
        self.assertFalse(paper["citationVerified"])
        apply_counts(paper, {identifiers(paper)[0]: {"OpenAlex": {"count": 0, "checked": "2026-12-01"}}})
        self.assertTrue(paper["citationVerified"])

    @patch("backend.daily.oa.discover")
    @patch("backend.daily.supplements.supplement")
    @patch("backend.daily.supplements.discover")
    @patch("backend.daily.collect")
    def test_no_timestamp_churn_and_below_threshold_rejected(self, collect, discover, supplement, oa_discover):
        data = deepcopy(self.raw)
        data["fallback"] = []
        before = deepcopy(data)
        oa_discover.return_value = data.pop("openalex"), {}, []
        discover.return_value = data.pop("published"), {}, True
        supplement.return_value = data.pop("supplementalCitations")
        data.pop("updated")
        collect.return_value = data
        self.assertEqual(daily.refresh(before, datetime.now(timezone.utc)), before)
        data["high_cited"][0]["citations"] = 0
        with self.assertRaises(ValueError):
            validate(data)

    @patch("backend.openalex.Service.get_json", return_value={})
    def test_realtime_failure_is_not_empty_success(self, search):
        self.assertEqual(self.client.get("/api/search/realtime?keyword=robot").status_code, 502)

    @patch("backend.openalex.Service.get_json")
    def test_realtime_returns_openalex_counts(self, search):
        search.return_value = {"results": [dict(id="https://openalex.org/W123", cited_by_count=0,
            publication_date="2025-05-01", title="Control barrier functions for robots")]}
        data = self.client.get("/api/search/realtime?keyword=robot").json
        self.assertEqual(data["total"], 1)
        self.assertTrue(data["papers"][0]["citationVerified"])
        self.assertEqual(data["papers"][0]["citationSource"], "OpenAlex")
        self.assertIn('"robot"', search.call_args.args[1]["filter"])
