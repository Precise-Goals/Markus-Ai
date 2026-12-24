import http.client
import io
import unittest
import urllib.error
from unittest.mock import patch

from features.router import MarkusRouter
from features.web_search import SearchError, perform_web_search

PAGE = '<a class="result__snippet" href="#">Pune is <b>28 degrees</b> &amp; sunny today.</a>'


class SearchTest(unittest.TestCase):
    def search(self, **reply):
        with patch("urllib.request.urlopen", **reply):
            return perform_web_search("weather in Pune")

    def test_reads_plain_text_from_the_page(self):
        self.assertEqual(
            self.search(return_value=io.BytesIO(PAGE.encode())), ["Pune is 28 degrees & sunny today."]
        )

    def test_failures_are_not_results(self):
        for problem in (urllib.error.URLError("offline"), http.client.IncompleteRead(b"half a page")):
            with self.assertRaisesRegex(SearchError, "internet connection"):
                self.search(side_effect=problem)
        with self.assertRaisesRegex(SearchError, "refuses automatic searches"):
            self.search(return_value=io.BytesIO(b"<p>Unfortunately, bots use DuckDuckGo too.</p>"))
        with self.assertRaisesRegex(SearchError, "no clear results"):
            self.search(return_value=io.BytesIO(b"<html></html>"))

    def test_a_failure_is_spoken_directly(self):
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            self.assertEqual(MarkusRouter().route("search weather in Pune")[0], "TOOL")
