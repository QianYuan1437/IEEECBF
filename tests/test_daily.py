import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

from backend import daily, arxiv as ar


class DailyTests(unittest.TestCase):
    def test_cross_site_search_reused(self):
        provider = Mock()
        raw = provider.search_s2
        raw.return_value.json.return_value = {"data":[{"paperId":"id","citationCount":101}]}
        counts = {}
        search = daily.shared_search(provider, counts)
        search("control barrier function", limit=100, offset=0)
        search("control barrier function")
        self.assertEqual(raw.call_count,1)
        self.assertEqual(counts,{"id":101})

    def test_partial_query_keeps_prior_records_and_deduplicates(self):
        old = [{"paperId":"abc","title":"Alpha","citations":32},
               {"paperId":"xyz","title":"Gamma"}]
        fresh = [{"paperId":"abc","title":"Alpha revised","citations":40},
                 {"paperId":"def","title":"Beta"}]
        self.assertEqual(daily.merge_partial(fresh,old,300),fresh+[old[1]])
        self.assertEqual(daily.merge_partial(fresh,old,2),fresh)

    @patch("backend.daily.time.sleep")
    def test_repeated_author_errors_stop_requests(self, sleep):
        provider = Mock()
        raw = provider.search_s2
        raw.return_value = None
        search = daily.shared_search(provider, {})
        search.author_mode = True
        for i in range(30):
            self.assertIsNone(search(str(i)))
        self.assertEqual(raw.call_count, 3)
        self.assertEqual(search.errors, 30)

    def test_feed_parsed_once_and_projected(self):
        atom = ET.fromstring("""<feed xmlns="http://www.w3.org/2005/Atom">
          <entry><id>https://arxiv.org/abs/2112.12345v2</id><title>Control barrier function</title>
          <published>2026-01-02</published><summary>Test</summary><author><name>A</name></author>
          <category term="cs.RO"/></entry></feed>""")
        latest = ar.latest_from_feed(atom)
        self.assertEqual(daily.preprint(latest[0])["paperId"], "arxiv:2112.12345v2")
        self.assertEqual(latest[0]["subjects"],["cs.RO"])

    @patch("backend.daily.ar.fetch_cbf_feed", return_value=object())
    @patch("backend.daily.ar.latest_from_feed")
    @patch("backend.daily.ar.fetch_high_citation_papers", return_value=[])
    @patch("backend.daily.ar.build_authors", return_value=[])
    @patch("backend.daily.ar.fetch_conference_papers", return_value=[])
    def test_projection_preserves_entire_preprint_feed(self, conf, authors, high, feed, root):
        provider = Mock()
        provider.fetch_cbf_papers_ieee.return_value = [{}]
        provider.fetch_high_cited_cbf.return_value = [{}]
        provider._is_cbf_paper.return_value = False
        feed.return_value = [dict(title="Control-barrier safety filter", arxiv_id="1234.56789v2",
                                  authors=["A"], abstract="", subjects=[], date="2026", url="",
                                  citations=0)]
        old = dict(latest=[], high_citation=[{}], authors=[("A", [], [])], conferences=[{}])
        ieee = daily.collect(provider, old, dict(latest=[], high_cited=[]), {})
        self.assertEqual(ieee["arxiv"], [daily.preprint(feed.return_value[0])])

    @patch("backend.daily.ar.fetch_cbf_feed", return_value=None)
    @patch("backend.daily.ar.fetch_high_citation_papers", return_value=[])
    def test_no_publication_on_outage(self, high, feed):
        provider = Mock()
        provider.fetch_cbf_papers_ieee.return_value = []
        provider.fetch_high_cited_cbf.return_value = []
        with self.assertRaisesRegex(RuntimeError,"All primary"):
            daily.collect(provider, {"latest":[{}],"high_citation":[{}]},
                          {"latest":[{}],"high_cited":[{}]}, {})
