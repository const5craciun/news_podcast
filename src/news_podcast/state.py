"""Pipeline state — the central data structure that flows through all steps.

Uses a copy-on-write pattern with dataclass.replace() to prevent
accidental mutation between pipeline steps.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from .schema import (
    AudioOutput,
    FetchedArticles,
    NewsSource,
    PodcastScript,
    RunEvent,
    SearchResults,
    StepResult,
    StepStatus,
    UsageRecord,
)


@dataclass
class PipelineState:
    """Immutable-ish state that passes through the pipeline.

    Each step returns a new instance with updated fields (copy-on-write)
    to avoid accidental mutation between steps.

    Attributes:
        run_id: Unique identifier for this pipeline execution.
        sources: News sources to scrape (from config).
        started_at: When the pipeline started.
        search_results: Output of Step 1 (None = not yet executed).
        fetched_articles: Output of Step 2.
        podcast_script: Output of Step 3.
        audio_output: Output of Step 4.
        has_news: Single flag for conditional routing. Set to False
                  by search or fetch if nothing is found.
        steps: Per-step metadata (status, timing, errors).
    """

    run_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    sources: list[NewsSource] = field(default_factory=list)
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Step outputs — None means "not yet executed"
    search_results: SearchResults | None = None
    fetched_articles: FetchedArticles | None = None
    podcast_script: PodcastScript | None = None
    audio_output: AudioOutput | None = None

    # Conditional routing flag
    has_news: bool = True

    # Per-step metadata
    steps: dict[str, StepResult] = field(default_factory=dict)

    # Token usage + estimated cost per LLM/TTS call
    usage_records: list[UsageRecord] = field(default_factory=list)

    # Debug events for HTML trace report
    events: list[RunEvent] = field(default_factory=list)

    # ── Convenience mutators (copy-on-write) ───────────────────────────

    def with_step_result(self, step_name: str, result: StepResult) -> PipelineState:
        """Return a new PipelineState with an updated step result."""
        new_steps = {**self.steps, step_name: result}
        return replace(self, steps=new_steps)

    def with_usage(self, *records: UsageRecord) -> PipelineState:
        """Return a new PipelineState with additional usage records appended."""
        if not records:
            return self
        return replace(self, usage_records=[*self.usage_records, *records])

    def with_event(
        self,
        *,
        step: str,
        kind: str,
        message: str,
        data: dict | None = None,
    ) -> PipelineState:
        """Return a new PipelineState with a single additional debug event."""
        event = RunEvent(step=step, kind=kind, message=message, data=data or {})
        return replace(self, events=[*self.events, event])

    def with_output(self, **kwargs) -> PipelineState:
        """Return a new PipelineState with updated output fields.

        Example:
            state = state.with_output(
                search_results=results,
                has_news=len(results.items) > 0,
            )
        """
        return replace(self, **kwargs)

    def start_step(self, step_name: str) -> PipelineState:
        """Mark a step as running."""
        return self.with_step_result(
            step_name,
            StepResult(
                step_name=step_name,
                status=StepStatus.RUNNING,
                started_at=datetime.now(timezone.utc),
            ),
        )

    @property
    def is_complete(self) -> bool:
        """True if the pipeline finished (audio was generated or no news)."""
        if self.audio_output is not None:
            return True
        if not self.has_news:
            return True
        return False

    @property
    def failed_steps(self) -> list[StepResult]:
        """List of steps that failed."""
        return [s for s in self.steps.values() if s.status == StepStatus.FAILED]

    @property
    def total_cost_usd(self) -> float:
        """Total estimated cost across all recorded LLM/TTS calls."""
        return sum(r.cost_usd for r in self.usage_records)

    @property
    def total_tokens(self) -> int:
        """Total input+output tokens across all LLM calls."""
        return sum(r.total_tokens for r in self.usage_records)
