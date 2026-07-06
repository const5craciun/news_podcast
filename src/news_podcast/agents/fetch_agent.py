"""Step 2: Fetch.

Fetches article content for each search result URL using PydanticAI's built-in
web fetch implementation (client-side HTTP + HTML→markdown conversion).

This step is deterministic (no LLM): it cannot "forget" to fetch URLs and is
more reliable/cheaper than delegating tool calls to a model.
"""

from __future__ import annotations

import logging

from pydantic_ai.common_tools.web_fetch import WebFetchLocalTool
from pydantic_ai.messages import BinaryContent

from ..schema import FetchedArticle, FetchedArticles
from ..state import PipelineState
from . import PipelineDeps

logger = logging.getLogger(__name__)


async def run_fetch(
    state: PipelineState,
    deps: PipelineDeps,
) -> PipelineState:
    """Execute the fetch step of the pipeline."""
    if not state.has_news or not state.search_results or not state.search_results.items:
        logger.info("Skipping fetch step: no search results available", extra={"run_id": state.run_id})
        return state.with_output(has_news=False)

    search_items = state.search_results.items
    if deps.max_articles_total and deps.max_articles_total > 0:
        search_items = search_items[: deps.max_articles_total]
        state = state.with_event(
            step="fetch",
            kind="limit",
            message="Capped articles for fetch step",
            data={"max_articles_total": deps.max_articles_total, "urls_to_fetch": len(search_items)},
        )

    logger.info("Running fetch step", extra={"run_id": state.run_id, "urls_to_fetch": len(search_items)})

    fetcher = WebFetchLocalTool(
        max_content_length=deps.fetch_max_content_length,
        allow_local_urls=False,
        timeout=30,
        allowed_domains=None,
        blocked_domains=None,
        headers=None,
    )

    articles: list[FetchedArticle] = []
    errors: list[str] = []

    for item in search_items:
        url = str(item.url)
        state = state.with_event(
            step="fetch",
            kind="url_visit",
            message="Fetching URL",
            data={"url": url, "source": item.source_name, "title": item.title},
        )
        try:
            result = await fetcher(url)
            if isinstance(result, BinaryContent):
                errors.append(f"{url} (binary content: {result.media_type})")
                state = state.with_event(
                    step="fetch",
                    kind="url_result",
                    message="Skipped (binary content)",
                    data={"url": url, "media_type": result.media_type},
                )
                continue

            title = (result.get("title") or "").strip() or item.title
            content = (result.get("content") or "").strip()
            if len(content) < 50:
                errors.append(f"{url} (no usable content)")
                state = state.with_event(
                    step="fetch",
                    kind="url_result",
                    message="No usable content",
                    data={
                        "url": url,
                        "title": title,
                        "content_length": len(content),
                    },
                )
                continue

            articles.append(
                FetchedArticle(
                    title=title,
                    url=url,
                    content=content,
                    source_name=item.source_name,
                )
            )
            state = state.with_event(
                step="fetch",
                kind="url_result",
                message="Fetched content",
                data={
                    "url": url,
                    "title": title,
                    "content_length": len(content),
                    "content_preview": content[:800],
                },
            )
        except Exception as e:
            errors.append(f"{url} ({e})")
            state = state.with_event(
                step="fetch",
                kind="error",
                message="Fetch failed",
                data={"url": url, "error": str(e)},
            )

    fetched = FetchedArticles(articles=articles, fetch_errors=errors)

    logger.info(
        "Fetch step completed",
        extra={
            "run_id": state.run_id,
            "articles_fetched": len(fetched.articles),
            "errors": len(fetched.fetch_errors),
        },
    )
    state = state.with_event(
        step="fetch",
        kind="summary",
        message="Fetch step summary",
        data={
            "urls_requested": len(search_items),
            "articles_fetched": len(fetched.articles),
            "errors": fetched.fetch_errors[:50],
        },
    )

    return state.with_output(fetched_articles=fetched, has_news=len(fetched.articles) > 0)
