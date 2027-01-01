"""Reads short text snippets from a web search."""

import html
import http.client
import re
import urllib.parse
import urllib.request
from typing import List


class SearchError(Exception):
    """The search gave nothing to answer from. The message can be read aloud."""


def perform_web_search(query: str, max_results: int = 4) -> List[str]:
    """
    Performs lightweight, zero-dependency web search using DuckDuckGo HTML.
    Extracts clean text snippets without requiring third-party cloud API keys.
    """
    clean_query = query.strip()
    if not clean_query:
        raise SearchError("Please say what to search for.")

    encoded = urllib.parse.quote_plus(clean_query)
    url = f"https://html.duckduckgo.com/html/?q={encoded}"

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    req = urllib.request.Request(url, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=6.0) as response:
            html_content = response.read().decode("utf-8", errors="ignore")

        # Extract result snippets from DuckDuckGo HTML layout
        raw_snippets = re.findall(
            r'<a class="result__snippet[^"]*"[^>]*>(.*?)</a>',
            html_content,
            re.DOTALL,
        )

        cleaned_snippets = []
        for s in raw_snippets[:max_results]:
            # Remove HTML tags and decode entities
            text = re.sub(r"<[^>]+>", "", s)
            text = html.unescape(text).strip()
            text = re.sub(r"\s+", " ", text)
            if text and len(text) > 20:
                cleaned_snippets.append(text)

    except (OSError, http.client.HTTPException):
        raise SearchError("I couldn't reach the web search. Please check the internet connection.")
    if not cleaned_snippets and "bots use DuckDuckGo" in html_content:
        raise SearchError("The search website refuses automatic searches right now. Please try again later.")
    if not cleaned_snippets:
        raise SearchError(f"I found no clear results for {clean_query}.")
    return cleaned_snippets
