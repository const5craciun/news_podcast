"""Pipeline orchestrator — wires all 4 steps together.

Implements conditional routing (skip downstream steps if no news found),
retry logic with exponential backoff, and structured logging with
run_id correlation.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from datetime import datetime, timezone

from .agents import PipelineDeps, run_fetch, run_search, run_summarize, run_tts
from .config import AppConfig
from .history import append_run
from .logging_config import get_run_id_filter
from .report import generate_html_report
from .schema import StepResult, StepStatus
from .state import PipelineState

logger = logging.getLogger(__name__)

# Type alias for a step function
StepFn = Callable[[PipelineState, PipelineDeps], Coroutine[None, None, PipelineState]]


class NewsPipeline:
    """Orchestrates the 4-step news-to-podcast pipeline.

    The pipeline flow:
        SEARCH -> FETCH -> SUMMARIZE -> TTS

    If any step finds nothing, has_news is set to False and all
    downstream steps are skipped.
    """

    def __init__(self, config: AppConfig) -> None:
        """Initialize the pipeline from application configuration.

        Args:
            config: Validated application configuration.
        """
        self.config = config
        self._deps: PipelineDeps | None = None

    async def _get_deps(self) -> PipelineDeps:
        """Get or create pipeline dependencies."""
        if self._deps is None:
            self._deps = self.config.to_pipeline_deps()
        return self._deps

    async def run(self) -> PipelineState:
        """Execute the full pipeline with conditional routing.

        Returns:
            Final pipeline state with all step outputs and metadata.
        """
        deps = await self._get_deps()
        state = PipelineState(sources=list(self.config.news_sources))

        # Set run_id for log correlation
        get_run_id_filter().set_run_id(state.run_id)

        logger.info(
            "Pipeline starting",
            extra={
                "run_id": state.run_id,
                "sources": [s.name for s in state.sources],
            },
        )

        # ── Step 1: Search ────────────────────────────────────────
        state = await self._run_step(
            name="search",
            step_fn=run_search,
            state=state,
            deps=deps,
            can_skip=False,  # Search is always first
        )

        # ── Step 2: Fetch ─────────────────────────────────────────
        state = await self._run_step(
            name="fetch",
            step_fn=run_fetch,
            state=state,
            deps=deps,
            can_skip=True,
        )

        # ── Step 3: Summarize ─────────────────────────────────────
        state = await self._run_step(
            name="summarize",
            step_fn=run_summarize,
            state=state,
            deps=deps,
            can_skip=True,
        )

        # ── Step 4: TTS ───────────────────────────────────────────
        state = await self._run_step(
            name="tts",
            step_fn=lambda s, d: run_tts(
                s,
                d,
                output_dir=self.config.output.directory,
                filename_pattern=self.config.output.filename_pattern,
            ),
            state=state,
            deps=deps,
            can_skip=True,
        )

        # ── Final summary ──────────────────────────────────────────
        if state.audio_output:
            logger.info(
                "Pipeline completed successfully",
                extra={
                    "run_id": state.run_id,
                    "output_file": state.audio_output.file_path,
                    "duration_s": state.audio_output.duration_seconds,
                },
            )
        elif not state.has_news:
            logger.info(
                "Pipeline completed: no news found today",
                extra={"run_id": state.run_id},
            )
        else:
            failed = state.failed_steps
            logger.warning(
                "Pipeline completed with failures",
                extra={
                    "run_id": state.run_id,
                    "failed_steps": [f.step_name for f in failed],
                },
            )

        logger.info(
            "Run cost summary",
            extra={
                "run_id": state.run_id,
                "total_cost_usd": round(state.total_cost_usd, 6),
                "total_tokens": state.total_tokens,
            },
        )

        # ── Generate HTML trace report ─────────────────────────────
        try:
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            report_filename = self.config.output.report_filename_pattern.replace(
                "{date}", today
            )
            report_path = generate_html_report(
                state,
                output_dir=self.config.output.directory,
                filename=report_filename,
            )
            logger.info(
                "HTML report generated",
                extra={"run_id": state.run_id, "report_path": str(report_path)},
            )
        except Exception as e:
            logger.warning(
                "Failed to generate HTML report: %s",
                str(e),
                extra={"run_id": state.run_id, "error": str(e)},
            )

        # ── Update history store for deduplication ───────────────────
        try:
            if self.config.history.enabled:
                items = []
                if state.podcast_script and state.podcast_script.segments:
                    items = [
                        {"title": s.title, "url": str(s.url), "source": s.source_name}
                        for s in state.podcast_script.segments
                    ]
                elif state.fetched_articles and state.fetched_articles.articles:
                    items = [
                        {"title": a.title, "url": str(a.url), "source": a.source_name}
                        for a in state.fetched_articles.articles
                    ]
                elif state.search_results and state.search_results.items:
                    items = [
                        {"title": it.title, "url": str(it.url), "source": it.source_name}
                        for it in state.search_results.items
                    ]

                if items:
                    append_run(
                        self.config.history.file,
                        run_id=state.run_id,
                        items=items,
                    )
                    logger.info(
                        "History updated",
                        extra={
                            "run_id": state.run_id,
                            "history_file": self.config.history.file,
                            "items": len(items),
                        },
                    )
        except Exception as e:
            logger.warning(
                "Failed to update history: %s",
                str(e),
                extra={"run_id": state.run_id},
            )

        return state

    async def _run_step(
        self,
        name: str,
        step_fn: StepFn,
        state: PipelineState,
        deps: PipelineDeps,
        can_skip: bool,
    ) -> PipelineState:
        """Run a single pipeline step with conditional routing and retries.

        Args:
            name: Human-readable step name (for logging and tracking).
            step_fn: The async function that executes this step.
            state: Current pipeline state.
            deps: Pipeline dependencies.
            can_skip: Whether this step can be skipped if has_news is False.

        Returns:
            Updated pipeline state after step execution.
        """
        # Check conditional routing
        if can_skip and not state.has_news:
            logger.info(
                "Step skipped: no news available",
                extra={"run_id": state.run_id, "step": name},
            )
            return state.with_step_result(
                name,
                StepResult(step_name=name, status=StepStatus.SKIPPED),
            )

        state = state.start_step(name)
        retry_config = self.config.retry

        for attempt in range(retry_config.max_retries + 1):
            try:
                logger.info(
                    "Executing step" + (f" (attempt {attempt + 1})" if attempt > 0 else ""),
                    extra={"run_id": state.run_id, "step": name, "attempt": attempt + 1},
                )

                started = datetime.now(timezone.utc)
                new_state = await step_fn(state, deps)
                completed = datetime.now(timezone.utc)
                duration_ms = (completed - started).total_seconds() * 1000

                logger.info(
                    "Step completed",
                    extra={
                        "run_id": state.run_id,
                        "step": name,
                        "duration_ms": round(duration_ms, 0),
                        "attempt": attempt + 1,
                    },
                )

                return new_state.with_step_result(
                    name,
                    StepResult(
                        step_name=name,
                        status=StepStatus.COMPLETED,
                        started_at=started,
                        completed_at=completed,
                        retry_count=attempt,
                        duration_ms=round(duration_ms, 0),
                    ),
                )

            except Exception as e:
                logger.error(
                    f"Step attempt {attempt + 1} failed: {e}",
                    extra={"run_id": state.run_id, "step": name, "error": str(e)},
                )

                if attempt < retry_config.max_retries:
                    backoff = retry_config.backoff_base_seconds ** (attempt + 1)
                    logger.info(
                        f"Retrying in {backoff:.1f}s...",
                        extra={"run_id": state.run_id, "step": name},
                    )
                    await asyncio.sleep(backoff)
                else:
                    logger.error(
                        f"Step failed after {retry_config.max_retries + 1} attempts",
                        extra={"run_id": state.run_id, "step": name},
                    )
                    return state.with_step_result(
                        name,
                        StepResult(
                            step_name=name,
                            status=StepStatus.FAILED,
                            error_message=str(e),
                            retry_count=attempt,
                        ),
                    )

        # Should never reach here, but satisfy the type checker.
        return state

    async def close(self) -> None:
        """Close the HTTP client and release resources."""
        if self._deps and self._deps.http_client:
            await self._deps.http_client.aclose()
