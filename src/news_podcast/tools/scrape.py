"""HTML scraping utility for sources without a usable RSS feed.

Several AI newsletters (Superhuman AI, The Rundown AI, Forward Future AI) publish
their latest issues on a web page rather than a machine-readable feed. This tool
fetches such a page, extracts candidate article links, and returns them as
validated ``SearchResultItem`` objects — the same schema the RSS and Serper tools
produce, so the rest of the pipeline is unaffected.

Content of each article is still retrieved later by the fetch step; this tool only
performs *link discovery*.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from ..schema import SearchResultItem

logger = logging.getLogger(__name__)

# Paths that are navigation/utility rather than article content.
_SKIP_PATH_PATTERNS = re.compile(
    r"/(about|contact|privacy|terms|login|signin|signup|subscribe|"
    r"category|categories|tag|tags|author|authors|page|feed|rss|"
    r"search|sitemap|advertise|careers|jobs)(/|$)",
    re.IGNORECASE,
)


async def scrape_latest(
    *,
    http_client: httpx.AsyncClient,
    url: str,
    source_name: str,
    max_results: int = 10,
    link_pattern: str | None = None,
) -> list[SearchResultItem]:
    """Scrape a page for article links.

    Args:
        http_client: Shared httpx async client.
        url: Page to scrape (a homepage or archive/listing page).
        source_name: Human-readable source name attached to each result.
        max_results: Maximum number of links to return.
        link_pattern: Optional regex; if given, only hrefs matching it are kept.

    Returns:
        A list of validated ``SearchResultItem`` objects (may be empty).
    """
    logger.info("Scrape fetch", extra={"source": source_name, "url": url})

    response = await http_client.get(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; news-podcast/1.0)"},
        follow_redirects=True,
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    base_host = urlsplit(url).netloc.lower()
    pattern = re.compile(link_pattern) if link_pattern else None

    items: list[SearchResultItem] = []
    seen: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        title = " ".join(anchor.get_text().split())
        if not href or len(title) < 15:
            continue

        absolute = urljoin(url, href)
        split = urlsplit(absolute)
        if split.scheme not in ("http", "https"):
            continue
        # Stay on the source's own domain and skip the page we started from.
        if split.netloc.lower() != base_host or absolute.rstrip("/") == url.rstrip("/"):
            continue
        if _SKIP_PATH_PATTERNS.search(split.path):
            continue
        if pattern and not pattern.search(absolute):
            continue

        normalized = absolute.rstrip("/")
        if normalized in seen:
            continue
        seen.add(normalized)

        try:
            items.append(
                SearchResultItem(
                    title=title,
                    url=absolute,
                    snippet=title,
                    source_name=source_name,
                )
            )
        except ValueError:
            # Skip links that fail schema validation (e.g. malformed URLs).
            continue

        if len(items) >= max_results:
            break

    logger.info(
        "Scrape fetch completed",
        extra={"source": source_name, "results_count": len(items)},
    )
    return items
