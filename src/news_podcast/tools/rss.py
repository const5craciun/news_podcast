"""RSS/Atom scraping utilities.

For many sources (TechCrunch, Hacker News, etc.) RSS/Atom feeds are the most
reliable way to get *actual* story URLs without depending on search results.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import feedparser
import httpx

from ..schema import SearchResultItem

logger = logging.getLogger(__name__)


async def rss_fetch_latest(
    *,
    http_client: httpx.AsyncClient,
    rss_url: str,
    source_name: str,
    max_results: int = 10,
    max_age_hours: int = 36,
) -> list[SearchResultItem]:
    """Fetch and parse an RSS/Atom feed and return recent items."""
    logger.info(
        "RSS fetch",
        extra={"source": source_name, "rss_url": rss_url},
    )

    r = await http_client.get(rss_url, headers={"Accept": "application/rss+xml, application/atom+xml, text/xml;q=0.9, */*;q=0.1"})
    r.raise_for_status()

    parsed = feedparser.parse(r.text)
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=max_age_hours)

    items: list[SearchResultItem] = []
    for entry in (parsed.entries or [])[: max_results * 3]:
        link = getattr(entry, "link", None)
        title = getattr(entry, "title", None)
        if not link or not title:
            continue

        published_dt = _parse_entry_datetime(entry)
        if published_dt is not None and published_dt < cutoff:
            continue

        snippet = getattr(entry, "summary", None) or getattr(entry, "description", None) or title
        items.append(
            SearchResultItem(
                title=str(title).strip(),
                url=str(link).strip(),
                snippet=str(snippet).strip()[:400],
                source_name=source_name,
                published_date=published_dt,
            )
        )
        if len(items) >= max_results:
            break

    logger.info(
        "RSS fetch completed",
        extra={"source": source_name, "results_count": len(items)},
    )
    return items


def _parse_entry_datetime(entry) -> datetime | None:
    """Convert feedparser's published/updated fields into UTC datetime when possible."""
    for attr in ("published_parsed", "updated_parsed"):
        t = getattr(entry, attr, None)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc)
            except Exception:
                continue
    return None

