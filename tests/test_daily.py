import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from backend import daily, arxiv as ar


class DailyTests(unittest.TestCase):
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
    @patch("backend.daily.ar.build_authors", return_value=[])
    @patch("backend.daily.ar.fetch_conference_papers", return_value=[])
    def test_projection_preserves_entire_preprint_feed(self, conf, authors, feed, root):
        feed.return_value = [dict(title="Control-barrier safety filter", arxiv_id="1234.56789v2",
                                  authors=["A"], abstract="", subjects=[], date="2026", url="",
                                  citations=0)]
        old = dict(latest=[], arxiv=[], high_cited=[], high_citation=[{}], authors=[("A", [], [])], conferences=[{}])
        ieee = daily.collect(old, other_sources_ok=False)
        self.assertEqual(ieee["arxiv"], [daily.preprint(feed.return_value[0])])

    @patch("backend.daily.ar.fetch_cbf_feed", return_value=None)
    def test_no_publication_on_outage(self, feed):
        with self.assertRaisesRegex(RuntimeError, "All primary"):
            daily.collect({"arxiv": []}, other_sources_ok=False)
