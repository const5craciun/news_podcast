"""External tool integrations for article discovery.

The search step discovers article URLs via three interchangeable tools, all of
which return validated ``SearchResultItem`` objects:

- ``rss_fetch_latest`` — parse an RSS/Atom feed (preferred when available).
- ``scrape_latest`` — scrape a web page for links (newsletters without a feed).
- ``serper_search`` — Serper.dev Google Search API (fallback).

Article *content* is retrieved later by the fetch step using PydanticAI's
built-in ``web_fetch`` tool (see ``agents/fetch_agent.py``).
"""

from __future__ import annotations

from .rss import rss_fetch_latest
from .scrape import scrape_latest
from .serper import serper_search

__all__ = ["serper_search", "rss_fetch_latest", "scrape_latest"]
