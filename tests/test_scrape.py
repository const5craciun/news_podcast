"""Tests for the HTML scraping tool (link discovery)."""

from __future__ import annotations

import httpx

from news_podcast.tools.scrape import scrape_latest

_PAGE_HTML = """
<html>
  <body>
    <a href="/issues/the-big-ai-story-of-the-day">The Big AI Story Of The Day</a>
    <a href="/issues/another-长-headline-worth-reading">Another Long Headline Worth Reading</a>
    <a href="https://twitter.com/someone">Follow us on Twitter for updates daily</a>
    <a href="/about">About</a>
    <a href="/subscribe">Subscribe to our newsletter today</a>
    <a href="/issues/the-big-ai-story-of-the-day">The Big AI Story Of The Day</a>
    <a href="/x">short</a>
  </body>
</html>
"""


async def test_scrape_extracts_and_filters_links(httpx_mock) -> None:
    httpx_mock.add_response(url="https://news.example.com/", text=_PAGE_HTML)

    async with httpx.AsyncClient() as client:
        items = await scrape_latest(
            http_client=client,
            url="https://news.example.com/",
            source_name="Example",
            max_results=10,
        )

    urls = [str(i.url) for i in items]

    # Same-domain article links are kept and de-duplicated.
    assert "https://news.example.com/issues/the-big-ai-story-of-the-day" in urls
    assert urls.count("https://news.example.com/issues/the-big-ai-story-of-the-day") == 1

    # External domains, nav/utility paths, and too-short titles are dropped.
    assert all("twitter.com" not in u for u in urls)
    assert all("/about" not in u for u in urls)
    assert all("/subscribe" not in u for u in urls)
    assert all(not u.endswith("/x") for u in urls)

    # Every item is a validated schema object carrying the source name.
    assert all(i.source_name == "Example" for i in items)


async def test_scrape_respects_max_results(httpx_mock) -> None:
    httpx_mock.add_response(url="https://news.example.com/", text=_PAGE_HTML)

    async with httpx.AsyncClient() as client:
        items = await scrape_latest(
            http_client=client,
            url="https://news.example.com/",
            source_name="Example",
            max_results=1,
        )

    assert len(items) == 1
