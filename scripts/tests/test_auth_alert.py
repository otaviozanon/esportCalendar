"""Testes do alerta de HTTP 401 nos provedores de scraping (nao usa rede)."""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

import generate_ics
import scraper


class AuthFailureDetectionTest(unittest.TestCase):
    def setUp(self):
        scraper._auth_failures.clear()

    def test_scrapedo_401_is_recorded(self):
        response = MagicMock()
        response.status_code = 401
        response.raise_for_status.side_effect = requests.HTTPError(response=response)

        with patch.object(scraper, "SCRAPE_DO_API_KEY", "fake"), \
             patch.object(scraper._session, "get", return_value=response):
            with self.assertRaises(requests.HTTPError):
                scraper._fetch_scrapedo("https://example.com")

        self.assertEqual(scraper.get_auth_failures(), {"Scrape.do"})


class AuthIssueNotificationTest(unittest.TestCase):
    def test_does_not_duplicate_open_issue(self):
        existing = MagicMock()
        existing.json.return_value = [{"title": generate_ics.AUTH_ISSUE_TITLE}]

        with patch.dict(os.environ, {"GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "owner/repo"}), \
             patch.object(generate_ics.requests, "get", return_value=existing), \
             patch.object(generate_ics.requests, "post") as post:
            created = generate_ics.notify_auth_failure({"Scrape.do"})

        self.assertFalse(created)
        post.assert_not_called()

    def test_creates_issue_with_owner_assigned(self):
        existing = MagicMock()
        existing.json.return_value = []
        created_resp = MagicMock()

        with patch.dict(os.environ, {"GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "owner/repo"}), \
             patch.object(generate_ics.requests, "get", return_value=existing), \
             patch.object(generate_ics.requests, "post", return_value=created_resp) as post:
            created = generate_ics.notify_auth_failure({"Bright Data", "Scrape.do"})

        self.assertTrue(created)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["title"], generate_ics.AUTH_ISSUE_TITLE)
        self.assertEqual(payload["assignees"], ["owner"])
        self.assertIn("Bright Data, Scrape.do", payload["body"])


if __name__ == "__main__":
    unittest.main()
