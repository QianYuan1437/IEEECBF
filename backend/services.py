"""Bounded requests. Each provider gets its own clock and cooldown per run."""
import os
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import requests


def retry_after(value, default=6):
    try:
        return max(0, int(value))
    except (ValueError, TypeError):
        try:
            when = parsedate_to_datetime(value)
            return max(0, (when - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return default


API_HOSTS = {"Semantic Scholar": "api.semanticscholar.org",
             "OpenAlex": "api.openalex.org", "Crossref": "api.crossref.org"}


class Service:
    def __init__(self, name, budget, interval=1.1):
        self.name = name
        self.interval = interval
        self.budget = budget
        self.calls = self.throttles = self.successes = self.keyed_calls = 0
        self.auth_errors = 0
        self.estimated_credits = 0
        self.blocked = False
        self.next_call = 0

    def request(self, url, *, params, body=None, timeout=25):
        target = urlsplit(url)
        if target.scheme != "https" or target.netloc != API_HOSTS[self.name]:
            raise ValueError("Unexpected provider origin")
        headers = {"User-Agent": "IEEECBF/2.0 (+https://github.com/QianYuan1437/IEEECBF)"}
        params = dict(params)
        if self.name == "Semantic Scholar" and os.getenv("S2_API_KEY"):
            headers["x-api-key"] = os.environ["S2_API_KEY"]
        if self.name == "OpenAlex" and os.getenv("OPENALEX_API_KEY"):
            headers["Authorization"] = "Bearer " + os.environ["OPENALEX_API_KEY"]
        for attempt in range(2):
            if self.blocked or self.calls >= self.budget:
                return None
            time.sleep(max(0, self.next_call - time.monotonic()))
            self.next_call = time.monotonic() + self.interval
            self.calls += 1
            if self.name == "OpenAlex":
                # Count every attempt, including failed responses, as a conservative estimate.
                self.estimated_credits += 10 if ".search:" in params.get("filter", "") else 1
            if "x-api-key" in headers or "Authorization" in headers:
                self.keyed_calls += 1
            options = dict(params=params, timeout=timeout, headers=headers, allow_redirects=False)
            try:
                response = (requests.get(url, **options) if body is None
                            else requests.post(url, json=body, **options))
            except requests.RequestException:
                # Exception messages may contain request details. Log only the provider.
                print(f"::warning::{self.name} connection error")
                self.next_call = time.monotonic() + 3
                continue
            status = response.status_code
            if status == 200:
                self.successes += 1
                return response
            if status in (401, 403):
                self.auth_errors += 1
            if status == 429:
                self.throttles += 1
            if status in (401, 403, 429) or status >= 500:
                wait = retry_after(response.headers.get("Retry-After"))
                if status == 429:
                    # Back off across intermittent throttles too. Consecutive
                    # 429s still stop the run before another retry.
                    wait = max(wait, 6 * 2 ** min(self.throttles - 1, 3))
                if status in (401, 403) or wait > 45 or (attempt and status == 429):
                    self.blocked = True
                    print(f"::warning::{self.name} HTTP {status}, pausing this provider for the run")
                    return None
                self.next_call = time.monotonic() + max(self.interval, wait)
                continue
            print(f"::warning::{self.name} HTTP {status}")
            return None
        return None

    def get_json(self, url, params):
        response = self.request(url, params=params)
        if response is not None:
            try:
                payload = response.json()
                if isinstance(payload, dict):
                    return payload
            except ValueError:
                pass
        return {}
