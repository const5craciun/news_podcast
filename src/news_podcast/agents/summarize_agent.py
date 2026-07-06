"""Step 3: Summarize Agent.

Summarizes each fetched article and assembles a complete podcast script.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from pydantic_ai import Agent, RunContext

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
)


@summarize_agent.system_prompt
def _summarize_system_prompt(ctx: RunContext[PipelineDeps]) -> str:
    """Return the configurable system prompt (see `prompts.summarize` in config.yaml)."""
    return ctx.deps.summarize_system_prompt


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
        # Substitute placeholders literally (content may contain braces).
        articles_text += (
            deps.summarize_article_template.replace("{index}", str(i))
            .replace("{title}", article.title)
            .replace("{source_name}", article.source_name)
            .replace("{url}", str(article.url))
            .replace("{content}", content)
        )

    today = datetime.now(timezone.utc).strftime("%B %d, %Y")
    prompt = deps.summarize_user_prompt_template.replace("{today}", today).replace(
        "{articles_text}", articles_text
    )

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
