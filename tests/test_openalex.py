import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from backend import catalog, daily, openalex, supplements
from backend.services import Service

TODAY = date(2026, 12, 28)


def work(title, count=100, venue="IEEE Transactions on Automatic Control", **extra):
    return dict(id="https://openalex.org/W123", doi="https://doi.org/10.1109/example",
                title=title, publication_date="2026-12-01", cited_by_count=count,
                primary_location={"source": {"display_name": venue}},
                authorships=[{"author": {"display_name": "Alice Example"}}], **extra)


class OpenAlexTests(unittest.TestCase):
    def test_phrase_must_be_present_in_reconstructed_abstract(self):
        index = {"barrier": [2], "control": [1, 7], "function": [3], "A": [0],
                 "prescribed": [5], "time": [6], "for": [4]}
        self.assertEqual(openalex.abstract(index), "A control barrier function for prescribed time control")
        row = work("Safe controllers", abstract_inverted_index=index)
        p = openalex.parse(row, "ptc", TODAY)
        self.assertEqual(p["topics"], ["ptc"])
        self.assertEqual(p["doi"], "10.1109/example")
        for text in ("Prescribed-time control of robots", "Control Barrier Functions for Robots",
                     "Predefined time and control of the blood-brain barrier"):
            self.assertIsNone(openalex.parse(work(text), "ptc", TODAY))

    def test_thresholds_and_false_positives(self):
        for title in ("Cellular studies: proteins control barrier function in the colon",
                      "Dietary factors that control intestinal barrier function"):
            self.assertIsNone(openalex.parse(work(title), "high", TODAY))
        title = "Control-Barrier Functions and Safety"
        self.assertIsNone(openalex.parse(work(title, count=29), "high", TODAY))
        self.assertIsNotNone(openalex.parse(work(title, count=30), "high", TODAY))
        self.assertIsNone(openalex.parse(work(title, is_retracted=True), "high", TODAY))
        self.assertIsNone(openalex.parse(work(title, count=False), "high", TODAY))
        other = work(title, count=99, venue="Elsewhere")
        other["doi"] = "10.9999/elsewhere"
        self.assertIsNone(openalex.parse(other, "high", TODAY))
        other["cited_by_count"] = 100
        self.assertIsNotNone(openalex.parse(other, "high", TODAY))

    def test_one_record_in_both_searches_reuses_count(self):
        service = Service("OpenAlex", 32)
        hit = work("Control Barrier Functions for Predefined-Time Control")
        service.get_json = Mock(return_value={"meta": {"count": 1}, "results": [hit]})
        rows, observed, missing = openalex.discover(service, TODAY, [])
        self.assertEqual((len(rows), missing), (1, []))
        self.assertEqual(set(rows[0]["topics"]), {"ptc", "high"})
        raw = dict(authors=[], conferences=[], openalex=rows)
        cache = supplements.supplement(raw, {}, {}, service, TODAY, force=True, observed=observed)
        self.assertEqual(cache["10.1109/example"]["OpenAlex"]["count"], 100)
        self.assertEqual(service.get_json.call_count, 2)

    def test_scholar_verification_preserves_openalex_zero_and_date(self):
        row = openalex.parse(work("Control Barrier Functions for Prescribed-Time Safety", 0), "ptc", TODAY)
        daily.mark_verified(dict(authors=[], conferences=[], openalex=[row]), {})
        self.assertTrue(row["citationVerified"])
        self.assertEqual(row["citationChecked"], TODAY.isoformat())

    def test_partial_page_preserves_old_hits_without_restamping(self):
        old = openalex.parse(work("Control Barrier Functions"), "high", TODAY)
        old["citationChecked"] = "2026-12-24"
        service = Mock()
        fresh = work("Control Barrier Functions for Robots")
        fresh.update(id="https://openalex.org/W456", doi="10.1109/another")
        service.get_json.side_effect = [
            {}, {"meta": {"count": 2, "timed_out": True}, "results": [fresh]}]
        rows, observed, fallback = openalex.discover(service, TODAY, [old])
        self.assertIn("OpenAlex high", fallback)
        self.assertEqual(len(rows), 2)
        self.assertIn(old, rows)
        self.assertEqual(observed, {"10.1109/another": 100})

    @patch.dict("os.environ", {"S2_API_KEY": ""})
    @patch("backend.daily.ar.fetch_cbf_feed", return_value=None)
    @patch("backend.services.time.sleep")
    @patch("backend.services.requests.get")
    @patch("backend.services.requests.post")
    def test_without_scholar_or_other_feeds(self, post, get, sleep, feed):
        root = Path(__file__).resolve().parents[1]
        old = json.loads((root / "papers_data.json").read_text(encoding="utf-8"))
        cache = json.loads((root / "citations.json").read_text(encoding="utf-8"))
        hit = work("Control Barrier Functions for Prescribed-Time Safety")
        def respond(url, **kwargs):
            if url != supplements.OPENALEX:
                return Mock(status_code=503, headers={})
            result = Mock(status_code=200)
            result.json.return_value = {"meta": {"count": 1}, "results": [hit]}
            return result
        get.side_effect = respond
        data, _ = daily.refresh(old, cache, datetime(2026, 12, 28, tzinfo=timezone.utc))
        self.assertTrue(all("semanticscholar" not in call.args[0] for call in get.call_args_list))
        post.assert_not_called()
        papers = catalog.build(data)["papers"]
        p = next(row for row in papers if row["doi"] == "10.1109/example")
        self.assertTrue({"latest", "high_cited", "high_citation"} <= set(p["sources"]))
        self.assertEqual(p["citationSource"], "OpenAlex")
        self.assertNotIn("Semantic Scholar", p["citationSources"])
        self.assertEqual(Counter(p["sources"])["latest"], 1)
