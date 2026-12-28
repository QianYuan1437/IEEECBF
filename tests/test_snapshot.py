import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import requests

from backend import app, snapshot, catalog
from fetch_papers import publish


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "source.json"
        self.cache = self.root / "papers_data.json"
        self.page = self.root / "docs" / "index.html"
        self.paper = dict(title="CBF <robot>", url="https://arxiv.org/abs/1234",
                          authors=["A"], abstract="PTC", date=None, citations=90,
                          venueLabel='A & B\'s "journal"')
        self.now = datetime.now(timezone.utc)
        self.data = {key: [{**self.paper, "paperId": key}] for key in snapshot.GROUPS}
        self.data["arxiv"][0].update(arxivId="1234", subjects=["cs.RO"])
        self.data["high_citation"][0]["citations"] = 120
        self.data["authors"] = [["A", [self.data["arxiv"][0]], []]]
        self.data["conferences"] = [["CDC", [self.data["arxiv"][0]], []]]
        self.data["updated"] = self.now.isoformat()
        self.local_publish(self.data)

    def local_publish(self, data):
        self.source.write_text(json.dumps(data))
        publish(self.root, self.source)

    def test_render_and_skip_timestamp_only_update(self):
        before = self.cache.read_bytes(), self.page.read_bytes()
        html = self.page.read_text(encoding="utf-8")
        self.assertIn(r"CBF \u003crobot>", html)
        self.assertNotIn("<robot>", html)
        embedded = json.loads(html.split('type="application/json">')[1].split("</script>")[0])
        self.assertEqual(embedded, catalog.build(self.data))
        self.assertEqual(len(embedded["papers"]), 4)
        self.assertEqual(embedded["papers"][0]["venueLabel"], self.paper["venueLabel"])
        self.local_publish(dict(self.data, updated=(self.now + timedelta(minutes=1)).isoformat()))
        self.assertEqual(before, (self.cache.read_bytes(), self.page.read_bytes()))

    def test_refuse_to_overwrite(self):
        before = self.cache.read_bytes(), self.page.read_bytes()
        changed = {**self.data, "latest": [{**self.data["latest"][0], "title": "Changed"}]}
        for invalid in [
            {**self.data, "conferences": [["CDC", [], []]]}, {**self.data, "authors": []},
            {**self.data, "high_citation": self.data["high_cited"]},
            None, {}, {**self.data, "high_cited": []}, {**self.data, "arxiv": [{}]},
            {**self.data, "latest": [{**self.paper, "citations": None}]},
            {**self.data, "latest": [{**self.paper, "url": "javascript:void(0)"}]},
            {**changed, "updated": "bad"},
            {**changed, "updated": (self.now - timedelta(hours=2)).isoformat()},
            {**changed, "updated": (self.now + timedelta(days=1)).isoformat()},
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.local_publish(invalid)
            self.assertEqual(before, (self.cache.read_bytes(), self.page.read_bytes()))
        self.cache.unlink()
        with self.assertRaises(ValueError):
            self.local_publish({**changed, "updated": (self.now - timedelta(days=4)).isoformat()})

    @patch("backend.snapshot.requests.get")
    def test_static_publication_uses_only_shared_data(self, get):
        self.data["supplementalCitations"] = {"10.48550/arxiv.1234": {"OpenAlex": {"count": 127, "checked": "2026-01-01"}}}
        get.return_value.json.return_value = self.data
        publish(self.root)
        get.assert_called_once_with(snapshot.URL, timeout=45)
        self.assertIn('"citations":127', self.page.read_text(encoding="utf-8"))

    @patch("backend.snapshot.requests.get")
    def test_backend_preserves_data_when_offline(self, get):
        client = app.app.test_client()
        get.return_value.json.return_value = self.data
        with patch.object(app, "DATA_FILE", str(self.cache)), patch.object(app, "PAPERS_CACHE", {}), \
                patch.object(app, "CACHE_LOADED", False):
            res = client.post("/api/refresh")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json["arxiv"], 1)
            get.assert_called_once_with(snapshot.URL, timeout=45)
            get.side_effect = requests.Timeout()
            self.assertEqual(client.post("/api/refresh").status_code, 502)
            self.assertEqual(client.get("/api/search?keyword=robot").json["total"], 4)
            self.assertEqual(client.get("/api/stats").json["total_citations"], 0)
            self.assertEqual(client.get("/api/venues").json["venues"][0]["count"], 4)
            self.assertEqual(json.loads(self.cache.read_text()), self.data)
