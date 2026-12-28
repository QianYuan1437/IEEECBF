import json
import unittest
from pathlib import Path
from datetime import date, datetime, timezone
from unittest.mock import Mock, patch

from backend import catalog, citation_cache, daily, fetcher, supplements
from backend.services import Service

TODAY = date(2026, 12, 28)
KEY = "10.48550/arxiv.2612.12345"


class SupplementTests(unittest.TestCase):
    @patch("backend.services.time.sleep")
    @patch("backend.services.requests.get")
    @patch("backend.services.requests.post")
    def test_throttle_shared_by_search_and_batch(self, post, get, sleep):
        get.return_value.status_code = 429
        get.return_value.headers = {"Retry-After": "12"}
        service = Service("Semantic Scholar", 32)
        for i in range(12):
            self.assertIsNone(fetcher.search_s2(str(i), service=service))
        self.assertEqual(get.call_count, 2)
        self.assertTrue(service.blocked)
        self.assertGreater(sleep.call_args.args[0], 11)
        self.assertEqual(citation_cache.batch_counts(["sample"], service), {})
        post.assert_not_called()

    @patch("backend.services.time.sleep")
    @patch("backend.services.requests.get")
    def test_long_retry_after_stops_without_early_retry(self, get, sleep):
        get.return_value.status_code = 429
        get.return_value.headers = {"Retry-After": "120"}
        service = Service("OpenAlex", 24)
        self.assertEqual(service.get_json(supplements.OPENALEX, {}), {})
        self.assertTrue(service.blocked)
        self.assertEqual(get.call_count, 1)

    @patch("backend.services.time.sleep")
    @patch("backend.services.requests.get")
    def test_budget_and_recovery(self, get, sleep):
        client = Service("Crossref", 2)
        get.side_effect = [Mock(status_code=429, headers={}), Mock(status_code=200)]
        self.assertIsNotNone(client.request(supplements.CROSSREF, params={}))
        self.assertIsNone(client.request(supplements.CROSSREF, params={}))
        self.assertEqual((client.calls, client.throttles), (2, 1))

    def test_openalex_requires_exact_doi_or_arxiv_location(self):
        service = Service("OpenAlex", 24)
        service.get_json = Mock(return_value={"results": [
            {"doi": "https://doi.org/10.1109/a", "cited_by_count": 16,
             "locations": [{"landing_page_url": "https://arxiv.org/abs/2612.12345v2"}]},
            {"doi": "https://doi.org/10.1109/unrelated", "cited_by_count": 250},
            {"doi": KEY, "cited_by_count": False}, None]})
        self.assertEqual(dict(supplements.openalex_counts(service, [KEY])), {KEY: 16})
        service.get_json.return_value["results"].append({"doi": KEY, "cited_by_count": 22})
        self.assertEqual(dict(supplements.openalex_counts(service, [KEY])), {})

    def test_counts_not_added_or_silently_replaced(self):
        alt = {KEY: {"OpenAlex": {"count": 9, "checked": "2026-12-26"},
                     "Crossref": {"count": 0, "checked": "2026-12-26"}}}
        for count, verified, result in [(0, False, 9), (0, True, 9), (150, True, 9), (50, False, 9)]:
            p = dict(arxivId="2612.12345v2", citations=count, citationVerified=verified)
            supplements.apply_counts(p, alt)
            self.assertEqual(p["citations"], result)
            self.assertEqual(p["citationSources"]["OpenAlex"]["count"], 9)
            if verified:
                self.assertEqual(p["citationSources"]["Semantic Scholar"]["count"], count)

    def test_cache_survives_failure_and_skips_recent(self):
        data = dict(arxiv=[{"arxivId": "2612.12345v2"}], authors=[], conferences=[])
        service = Service("OpenAlex", 24)
        service.get_json = Mock(return_value={})
        for day in ("2026-12-28", "2026-12-27"):
            prior = {KEY: {"OpenAlex": dict(count=10, checked=day)}}
            self.assertEqual(supplements.supplement(data, prior, {}, service, TODAY), prior)
        self.assertEqual(service.get_json.call_count, 1)

    def test_crossref_filter_and_failure_preservation(self):
        service = Mock()
        row = {"title": ["<b>Control Barrier Functions</b> for robots"], "DOI": "10.1109/Test",
               "container-title": ["IEEE Transactions on Robotics"], "published": {"date-parts": [[2026, 9]]},
               "is-referenced-by-count": 0}
        service.get_json.return_value = {"message": {"items": [
            None, row, dict(row, title=["Blood-brain barrier"]), dict(row, DOI="bad")]}}
        papers, counts, ok = supplements.discover(service, TODAY, [])
        self.assertEqual(len(papers), 1)
        self.assertTrue(ok)
        self.assertEqual(counts, {"10.1109/test": 0})
        service.get_json.return_value = {}
        self.assertEqual(supplements.discover(service, TODAY, papers), (papers, {}, False))

    @patch("backend.services.time.sleep")
    @patch.dict("os.environ", {"S2_API_KEY": "test-only"})
    @patch("backend.daily.ar.fetch_cbf_feed", return_value=None)
    @patch("backend.services.requests.get")
    def test_publication_survives_scholar_and_arxiv_outages(self, get, feed, sleep):
        root = Path(__file__).resolve().parents[1]
        raw = json.loads((root / "papers_data.json").read_text(encoding="utf-8"))
        cache = json.loads((root / "citations.json").read_text(encoding="utf-8"))
        raw["published"] = []
        row = {"title": ["Control Barrier Functions for test systems"], "DOI": "10.1109/fixture",
               "container-title": ["IEEE Transactions on Robotics"], "published": {"date-parts": [[2026, 12, 28]]},
               "is-referenced-by-count": 7}
        crossref = Mock(status_code=200)
        crossref.json.return_value = {"message": {"items": [row]}}
        get.side_effect = lambda url, **kwargs: (crossref if url == supplements.CROSSREF else
                                                 Mock(status_code=429, headers={"Retry-After": "90"}))
        result, _ = daily.refresh(raw, cache, datetime(2026, 12, 28, tzinfo=timezone.utc))
        self.assertIn("preprints", result["fallback"])
        self.assertIn("IEEE high", result["fallback"])
        self.assertEqual(len(result["arxiv"]), len(raw["arxiv"]))
        papers = catalog.build(result)["papers"]
        new = next(p for p in papers if p["doi"] == "10.1109/fixture")
        self.assertEqual((new["citationSource"], new["citations"]), ("Crossref", 7))
        self.assertEqual(len([c for c in get.call_args_list if "semanticscholar" in c.args[0]]), 1)

    def test_full_recheck_keeps_unmatched_cached_values(self):
        second = "10.48550/arxiv.2612.54321"
        data = dict(arxiv=[{"arxivId": "2612.12345"}, {"arxivId": "2612.54321"}],
                    authors=[], conferences=[])
        prior = {key: {"OpenAlex": dict(count=2, checked="2026-12-27")} for key in (KEY, second)}
        service = Service("OpenAlex", 24)
        service.get_json = Mock(return_value={"results": [{"doi": KEY, "cited_by_count": 3}]})
        result = supplements.supplement(data, prior, {}, service, TODAY, force=True)
        self.assertEqual(service.get_json.call_count, 1)
        self.assertEqual(result[KEY]["OpenAlex"], dict(count=3, checked=TODAY.isoformat()))
        self.assertEqual(result[second], prior[second])
