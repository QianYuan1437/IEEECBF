import unittest
from datetime import date
from unittest.mock import Mock, patch

import requests

from backend.citation_cache import synchronize, batch_counts

TODAY = date(2026, 12, 27)
KEY = "ARXIV:1609.06408"


class CitationTests(unittest.TestCase):
    def test_aliases_versions_and_search_counts(self):
        papers = [{"arxiv_id": "1609.06408v3"}, {"paperId": "arxiv:1609.06408v2"},
                  {"paperId": "abc", "arxivId": "1609.06408"}, {"paper_id": "abc"}]
        lookup = Mock(return_value={})
        db = synchronize(papers, {}, {"abc": 3453}, TODAY, lookup)
        self.assertEqual([p["citations"] for p in papers], [3453]*4)
        self.assertEqual(list(db), [KEY])
        lookup.assert_called_once_with([])
        self.assertEqual(synchronize([{"paper_id": "abc"}], db, {}, TODAY, lookup), db)
        self.assertEqual(lookup.call_args.args, ([],))

    def test_batch_dedupe_and_explicit_zero(self):
        for count in (0, 3467):
            papers = [{"arxiv_id": "1609.06408", "citations": 3453},
                      {"arxivId": "1609.06408v2"}]
            lookup = Mock(return_value={KEY: count})
            db = synchronize(papers, {}, {}, TODAY, lookup)
            self.assertEqual([p["citations"] for p in papers], [count, count])
            self.assertEqual(db[KEY]["count"], count)
            lookup.assert_called_once_with([KEY])

    @patch("backend.services.time.sleep")
    @patch("backend.citation_cache.requests.post")
    def test_failed_requests_preserve_input_and_stale_cache(self, post, sleep):
        for failure in (requests.Timeout(), requests.HTTPError("429")):
            with self.subTest(failure=failure):
                post.side_effect = failure
                paper = {"arxiv_id": "1609.06408", "citations": 3453}
                self.assertEqual(synchronize([paper], {}, {}, TODAY), {})
                self.assertEqual(paper["citations"], 3453)
                old = {KEY: {"count": 3453, "checked": "2026-12-01", "s2": []}}
                paper["citations"] = 0
                self.assertEqual(synchronize([paper], old, {}, TODAY), old)
                self.assertEqual(paper["citations"], 3453)

    @patch("backend.citation_cache.requests.post")
    def test_invalid_responses_do_not_poison_cache(self, post):
        post.return_value.status_code = 200
        for data in (ValueError(), [], {}, None, {"citationCount": None},
                     {"citationCount": -1}, {"citationCount": False},
                     {"citationCount": "invalid"}):
            with self.subTest(data=data):
                result = post.return_value.json
                result.side_effect = [data] if isinstance(data, ValueError) else [[data]]
                paper = {"arxiv_id": "2105.10241v1", "citations": 128}
                db = synchronize([paper], {}, {}, TODAY)
                self.assertEqual(paper["citations"], 128)
                self.assertEqual(db, {})

    @patch("backend.citation_cache.requests.post")
    def test_response_id_matching_and_expiry(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = [
            None, {"paperId": "not-requested", "citationCount": 10},
            {"paperId": "abc", "citationCount": 0},
            {"externalIds": {"ArXiv": "1609.06408"}, "citationCount": 3468}]
        self.assertEqual(batch_counts([KEY,"abc"]), {KEY:3468,"abc":0})
        old = {KEY: {"count": 3000, "checked": "2026-12-20"},
               "unused": {"count": 4, "checked": "2026-01-01"}}
        db = synchronize([{"arxiv_id": "1609.06408"}], old, {}, TODAY)
        self.assertEqual(db[KEY]["count"], 3468)
        self.assertNotIn("unused",db)

    def test_force_only_updates_successfully_checked_rows(self):
        old = {key: dict(count=5, checked="2026-12-26", s2=[]) for key in (KEY, "ARXIV:2111.23456")}
        papers = [dict(arxivId=key.split(":")[1]) for key in old]
        lookup = Mock(return_value={KEY: 5})
        fresh = synchronize(papers, old, {}, TODAY, lookup, force=True)
        lookup.assert_called_once_with(list(old))
        self.assertEqual(fresh[KEY]["checked"], TODAY.isoformat())
        self.assertEqual(fresh["ARXIV:2111.23456"], old["ARXIV:2111.23456"])
