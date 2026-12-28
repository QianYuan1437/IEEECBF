import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import requests

from backend import supplements
from backend.services import Service


@patch.dict("os.environ", {"OPENALEX_API_KEY": "unit-test-openalex"})
class ServiceAuthTests(unittest.TestCase):
    @patch("backend.services.time.sleep")
    @patch("backend.services.requests.get")
    def test_header_scope_and_metrics(self, get, sleep):
        get.return_value = Mock(status_code=200)
        alex = Service("OpenAlex", 1)
        alex.request(supplements.OPENALEX, params={"filter": "doi:10.1109/test"})
        Service("Crossref", 1).request(supplements.CROSSREF, params={})
        self.assertEqual((alex.keyed_calls, alex.successes), (1, 1))
        alex_headers = get.call_args_list[0].kwargs["headers"]
        self.assertEqual(alex_headers["Authorization"], "Bearer unit-test-openalex")
        self.assertEqual(set(alex_headers), {"User-Agent", "Authorization"})
        self.assertEqual(set(get.call_args.kwargs["headers"]), {"User-Agent"})
        for call in get.call_args_list:
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertNotIn("unit-test-", str(call.args))
            self.assertNotIn("unit-test-", str(call.kwargs["params"]))
            self.assertNotIn("api_key", call.kwargs["params"])

    @patch("backend.services.requests.get")
    def test_origin_is_checked_before_transmission(self, get):
        for url in ("http://api.openalex.org/works", "https://api.openalex.org.example.com/works",
                    supplements.CROSSREF, "https://api.openalex.org@other.example/"):
            with self.assertRaises(ValueError):
                Service("OpenAlex", 1).request(url, params={})
        get.assert_not_called()

    @patch("backend.services.time.sleep")
    @patch("backend.services.requests.get")
    def test_failed_authorization_never_logs_request_details(self, get, sleep):
        get.side_effect = [requests.ConnectionError("unit-test-openalex"),
                           Mock(status_code=403, headers={}, text="unit-test-openalex")]
        service = Service("OpenAlex", 2)
        with redirect_stdout(io.StringIO()) as output:
            self.assertIsNone(service.request(supplements.OPENALEX, params={}))
        self.assertNotIn("unit-test-", output.getvalue())
        self.assertEqual((service.auth_errors, service.throttles, service.successes), (1, 0, 0))

    @patch.dict("os.environ", {"OPENALEX_API_KEY": ""})
    @patch("backend.services.requests.get")
    def test_empty_secrets_use_public_access(self, get):
        get.return_value = Mock(status_code=200)
        service = Service("OpenAlex", 1)
        service.request(supplements.OPENALEX, params={})
        self.assertEqual(set(get.call_args.kwargs["headers"]), {"User-Agent"})
        self.assertEqual(service.keyed_calls, 0)

    @patch("backend.services.time.monotonic", return_value=1.0)
    @patch("backend.services.time.sleep")
    @patch("backend.services.requests.get")
    def test_intermittent_throttling_increases_backoff(self, get, sleep, monotonic):
        client = Service("OpenAlex", 12)
        throttled = Mock(status_code=429, headers={})
        ok = Mock(status_code=200)
        get.side_effect = [throttled, ok] * 4
        for _ in range(4):
            client.get_json(supplements.OPENALEX, {})
        waits = [call.args[0] for call in sleep.call_args_list if call.args[0] >= 6]
        self.assertEqual(waits, [6, 12, 24])
        self.assertTrue(client.blocked)
        self.assertEqual((client.calls, client.throttles, client.successes), (7, 4, 3))
