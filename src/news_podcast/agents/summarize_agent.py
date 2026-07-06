"""Step 3: Summarize Agent.

Summarizes each fetched article and assembles a complete podcast script.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from pydantic_ai import Agent

from ..cost import record_llm_usage
from ..schema import PodcastScript
from ..state import PipelineState
from . import PipelineDeps

logger = logging.getLogger(__name__)

summarize_agent = Agent[PipelineDeps, PodcastScript](
    model="openai:gpt-4o-mini",  # Placeholder; overridden at runtime
    output_type=PodcastScript,
    deps_type=PipelineDeps,
    defer_model_check=True,
    system_prompt=(
        "You are a professional news podcast scriptwriter. Create an engaging, "
        "conversational podcast script from the provided news articles.\n\n"
        "Hard constraint: keep the ENTIRE script within 150 tokens total. "
        "Do not truncate; instead, summarize more aggressively. If multiple "
        "articles are provided, cover at most 1 segment and combine the rest "
        "into a single brief mention.\n\n"
        "Structure:\n"
        "1. intro: A warm welcome with date and overview.\n"
        "2. segments: For each article, a 2-3 sentence summary with 2-3 key points.\n"
        "3. outro: Brief closing wrapping up the episode.\n"
        "4. full_text: Complete TTS-ready script combining all parts into flowing speech.\n\n"
        "IMPORTANT: full_text must be the complete script — do not truncate."
    ),
)


async def run_summarize(
    state: PipelineState,
    deps: PipelineDeps,
) -> PipelineState:
    """Execute the summarize step of the pipeline."""
    if not state.has_news or not state.fetched_articles or not state.fetched_articles.articles:
        logger.info("Skipping summarize step: no articles", extra={"run_id": state.run_id})
        return state.with_output(has_news=False)

    articles = state.fetched_articles.articles
    logger.info("Running summarize step", extra={"run_id": state.run_id, "articles_count": len(articles)})

    articles_text = ""
    for i, article in enumerate(articles, 1):
        content = article.content[:4000] if len(article.content) > 4000 else article.content
        articles_text += (
            f"\n--- ARTICLE {i} ---\n"
            f"Title: {article.title}\nSource: {article.source_name}\nURL: {article.url}\n"
            f"Content:\n{content}\n"
        )

    today = datetime.now(timezone.utc).strftime("%B %d, %Y")
    prompt = f"Today is {today}. Create a news podcast script from these articles.\n\n{articles_text}"

    try:
        result = await summarize_agent.run(
            prompt,
            deps=deps,
            model=deps.summarize_model,
            # NOTE: We keep the *content* within ~150 tokens via the prompt,
            # but the structured tool call wrapper needs extra tokens.
            model_settings={"max_tokens": 600},
        )

        podcast_script: PodcastScript = result.output
        state = state.with_event(
            step="summarize",
            kind="model_run",
            message="Summarize model completed",
            data={
                "model_id": deps.summarize_model_id,
                "prompt_length": len(prompt),
                "prompt_preview": prompt[:1500],
                "output_length": len(podcast_script.full_text),
                "output_preview": podcast_script.full_text[:1500],
            },
        )
        # Include the model message trace (truncated) so the HTML report shows what the model did.
        try:
            messages_json = result.all_messages_json()
            if len(messages_json) > 50_000:
                messages_json = messages_json[:50_000] + "\n... [truncated]"
            state = state.with_event(
                step="summarize",
                kind="model_messages",
                message="Model message trace (truncated)",
                data={"messages_json": messages_json},
            )
        except Exception:
            # Best-effort; don't fail the pipeline if message export changes.
            pass

        if deps.pricing is not None:
            state = state.with_usage(
                record_llm_usage(deps.pricing, "summarize", deps.summarize_model_id, result.usage)
            )

        logger.info(
            "Podcast script generated",
            extra={"run_id": state.run_id, "script_length": len(podcast_script.full_text), "segments_count": len(podcast_script.segments)},
        )

        return state.with_output(podcast_script=podcast_script, has_news=True)

    except Exception as e:
        logger.error("Summarization failed: %s", str(e), extra={"run_id": state.run_id, "error": str(e)})
        raise
