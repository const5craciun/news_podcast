"""Serper.dev web search client.

Serper is a Google Search API. We use it to discover *real* recent news
articles (titles, URLs, snippets) instead of asking an LLM to recall them
from memory. Article content is later retrieved with PydanticAI's built-in
`web_fetch` tool.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx

from ..schema import SearchResultItem

logger = logging.getLogger(__name__)

SERPER_SEARCH_URL = "https://google.serper.dev/news"


async def serper_search(
    http_client: httpx.AsyncClient,
    api_key: str,
    query: str,
    source_name: str,
    max_results: int = 5,
) -> list[SearchResultItem]:
    """Search Serper's Google News endpoint for recent articles.

    Args:
        http_client: Shared httpx async client.
        api_key: Serper API key.
        query: Search query string.
        source_name: Human-readable source name (attached to each result).
        max_results: Maximum number of results to return.

    Returns:
        A list of validated `SearchResultItem` objects (may be empty).
    """
    logger.info(
        "Serper search",
        extra={"source": source_name, "query": query},
    )

    try:
        response = await http_client.post(
            SERPER_SEARCH_URL,
            headers={
                "X-API-KEY": api_key,
                "Content-Type": "application/json",
            },
            json={"q": query, "num": max_results},
        )
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as e:
        logger.error(
            "Serper HTTP error",
            extra={
                "source": source_name,
                "status": e.response.status_code,
                "body": e.response.text[:300],
            },
        )
        raise
    except httpx.RequestError as e:
        logger.error(
            "Serper request error",
            extra={"source": source_name, "error": str(e)},
        )
        raise

    raw_results = data.get("news", []) or data.get("organic", [])
    items: list[SearchResultItem] = []

    for entry in raw_results[:max_results]:
        url = entry.get("link")
        title = entry.get("title")
        if not url or not title:
            continue

        snippet = entry.get("snippet") or entry.get("title") or ""
        items.append(
            SearchResultItem(
                title=title.strip(),
                url=url,
                snippet=snippet.strip() or title.strip(),
                source_name=source_name,
                published_date=_parse_date(entry.get("date")),
            )
        )

    logger.info(
        "Serper search completed",
        extra={"source": source_name, "results_count": len(items)},
    )
    return items


def _parse_date(value: str | None) -> datetime | None:
    """Best-effort parse of Serper's relative/absolute date strings.

    Serper returns values like "2 hours ago" or "Jun 28, 2026"; we only keep
    values we can parse cleanly and otherwise return None.
    """
    if not value:
        return None
    for fmt in ("%b %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None
