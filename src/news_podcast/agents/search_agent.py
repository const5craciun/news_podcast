"""Step 1: Search.

For each configured news source, queries Serper.dev (Google Search API) to
find real, recent articles. This is deterministic — no LLM is involved — so it
is cheap, fast, and free of hallucinated URLs.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from ..history import load_seen, normalize_title, normalize_url
from ..schema import SearchResultItem, SearchResults
from ..state import PipelineState
from ..tools import rss_fetch_latest, scrape_latest, serper_search
from . import PipelineDeps

logger = logging.getLogger(__name__)


async def run_search(
    state: PipelineState,
    deps: PipelineDeps,
) -> PipelineState:
    """Execute the search step using the Serper web search API."""
    logger.info(
        "Running search step",
        extra={"run_id": state.run_id, "sources_count": len(state.sources)},
    )

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=deps.max_age_hours)

    all_items: list[SearchResultItem] = []
    seen_urls: set[str] = set()

    history_seen = None
    if deps.history_enabled:
        history_seen = load_seen(deps.history_file, days=deps.history_days)

    for source in state.sources:
        source_url_norm = normalize_url(str(source.url))
        try:
            if source.rss_url:
                items = await rss_fetch_latest(
                    http_client=deps.http_client,
                    rss_url=str(source.rss_url),
                    source_name=source.name,
                    max_results=deps.max_results_per_source,
                    max_age_hours=deps.max_age_hours,
                )
                source_method = "rss"
            elif source.scrape_url:
                items = await scrape_latest(
                    http_client=deps.http_client,
                    url=str(source.scrape_url),
                    source_name=source.name,
                    max_results=deps.max_results_per_source,
                )
                source_method = "scrape"
            else:
                items = await serper_search(
                    http_client=deps.http_client,
                    api_key=deps.serper_api_key,
                    query=source.search_query,
                    source_name=source.name,
                    max_results=deps.max_results_per_source,
                )
                source_method = "serper"
        except Exception as e:
            logger.error(
                "Search failed for source: %s",
                str(e),
                extra={"source": source.name, "error": str(e)},
            )
            continue

        # Filter out obvious non-articles and duplicates:
        # - drop exact source homepage/list URL
        # - dedupe by normalized URL
        raw_count = len(items)
        filtered: list[SearchResultItem] = []
        for it in items:
            url_norm = normalize_url(str(it.url))
            if url_norm == source_url_norm:
                continue
            if url_norm in seen_urls:
                continue
            # If published_date exists, keep only recent items.
            if it.published_date is not None and it.published_date < cutoff:
                continue
            # History-based dedupe (last N days).
            if history_seen is not None:
                if normalize_url(str(it.url)) in history_seen.urls:
                    continue
                if normalize_title(it.title) in history_seen.titles:
                    continue
            seen_urls.add(url_norm)
            filtered.append(it)

        if filtered:
            logger.info(
                "Search results found",
                extra={"source": source.name, "count": len(filtered)},
            )
            state = state.with_event(
                step="search",
                kind="search_results",
                message=f"{source_method} returned {raw_count} result(s), kept {len(filtered)} for {source.name}",
                data={
                    "source": source.name,
                    "query": source.search_query,
                    "results": [
                        {"title": it.title, "url": str(it.url)} for it in filtered
                    ],
                },
            )
            all_items.extend(filtered)
        else:
            logger.info("No results for source", extra={"source": source.name})
            state = state.with_event(
                step="search",
                kind="search_results",
                message=f"{source_method} returned {raw_count} result(s), kept 0 for {source.name}",
                data={"source": source.name, "query": source.search_query},
            )

    has_news = len(all_items) > 0
    if not has_news:
        logger.info(
            "No news articles found across all sources",
            extra={"run_id": state.run_id},
        )

    return state.with_output(
        search_results=SearchResults(items=all_items, total_found=len(all_items)),
        has_news=has_news,
    )
