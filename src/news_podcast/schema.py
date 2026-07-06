"""Pydantic schemas — the data-validation layer for the whole pipeline.

Every input and output that crosses an agent/step boundary is defined here and
validated with Pydantic v2. Keeping all schemas in one module gives us a single
source of truth for the shape of data flowing through:

    search  -> SearchResults
    fetch   -> FetchedArticles
    summarize -> PodcastScript
    tts     -> AudioOutput

External, untrusted data (RSS/HTML scrapes, search APIs, LLM output) is coerced
into these models, so a malformed field fails fast and loudly instead of leaking
downstream.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class _StrictModel(BaseModel):
    """Base model for externally-sourced data.

    Strips surrounding whitespace from strings so noisy scraped/RSS text does
    not defeat validators such as ``min_length``.
    """

    model_config = ConfigDict(str_strip_whitespace=True)


# ── News Source Configuration ──────────────────────────────────────────────

class NewsSource(_StrictModel):
    """A configured news source to scrape.

    Resolution order at search time: ``rss_url`` (preferred) -> ``scrape_url``
    -> Serper web search using ``search_query``.
    """

    name: str = Field(..., min_length=1, description="Human-readable name, e.g. 'Superhuman AI'")
    url: HttpUrl = Field(..., description="Base URL of the news page")
    search_query: str = Field(
        default="",
        description="Serper search query (used only when no rss_url/scrape_url is set)",
    )
    rss_url: HttpUrl | None = Field(
        default=None,
        description="Optional RSS/Atom feed URL (preferred when available)",
    )
    scrape_url: HttpUrl | None = Field(
        default=None,
        description="Optional page to scrape for article links when there is no RSS feed",
    )

    @model_validator(mode="after")
    def require_a_discovery_method(self) -> NewsSource:
        """Every source needs at least one way to discover articles."""
        if not (self.rss_url or self.scrape_url or self.search_query):
            raise ValueError(
                f"Source '{self.name}' must define rss_url, scrape_url, or search_query"
            )
        return self


# ── Step 1: Search Results ─────────────────────────────────────────────────

class SearchResultItem(_StrictModel):
    """A single discovered article (from RSS, scraping, or web search)."""

    title: str = Field(..., min_length=1)
    url: HttpUrl
    snippet: str = Field(..., min_length=1)
    source_name: str = Field(..., min_length=1)
    published_date: datetime | None = None


class SearchResults(BaseModel):
    """Aggregated search results across all sources."""

    items: list[SearchResultItem] = Field(default_factory=list)
    searched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    total_found: int = 0

    @model_validator(mode="after")
    def set_total_found(self) -> SearchResults:
        """Auto-compute total_found from items if not explicitly set."""
        if self.total_found == 0 and self.items:
            self.total_found = len(self.items)
        return self


# ── Step 2: Fetched Articles ───────────────────────────────────────────────

class FetchedArticle(_StrictModel):
    """A fully fetched article with content."""

    title: str = Field(..., min_length=1)
    url: HttpUrl
    content: str = Field(..., min_length=50, description="Raw article text")
    source_name: str = Field(..., min_length=1)
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    word_count: int = 0

    @model_validator(mode="after")
    def set_word_count(self) -> FetchedArticle:
        """Auto-compute word_count from content if not explicitly set."""
        if self.word_count == 0 and self.content:
            self.word_count = len(self.content.split())
        return self


class FetchedArticles(BaseModel):
    """Collection of fetched articles."""

    articles: list[FetchedArticle] = Field(default_factory=list)
    fetch_errors: list[str] = Field(default_factory=list)


# ── Step 3: Summaries & Podcast Script ─────────────────────────────────────

class ArticleSummary(BaseModel):
    """A summarized version of a single article."""

    title: str = Field(..., min_length=1)
    source_name: str = Field(..., min_length=1)
    url: HttpUrl
    summary: str = Field(
        ...,
        min_length=30,
        description="2-3 sentence summary of the article",
    )
    key_points: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Key takeaways from the article",
    )
    relevance_score: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="How relevant this article is (0-1)",
    )


class PodcastScript(BaseModel):
    """The full podcast script assembled from summaries."""

    intro: str = Field(..., min_length=20, description="Podcast intro segment")
    segments: list[ArticleSummary] = Field(default_factory=list)
    outro: str = Field(..., min_length=20, description="Podcast closing segment")
    full_text: str = Field(
        ...,
        min_length=50,
        description="Complete TTS-ready text with intro + segments + outro",
    )
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    total_articles: int = 0

    @model_validator(mode="after")
    def set_total_articles(self) -> PodcastScript:
        """Auto-compute total_articles from segments if not explicitly set."""
        if self.total_articles == 0 and self.segments:
            self.total_articles = len(self.segments)
        return self


# ── Step 4: Audio Output ───────────────────────────────────────────────────

class AudioOutput(BaseModel):
    """Result of TTS generation."""

    file_path: str = Field(..., min_length=1, description="Path to the generated MP3 file")
    duration_seconds: float = Field(default=0.0, ge=0.0)
    file_size_bytes: int = Field(default=0, ge=0)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ── Pipeline Status Tracking ───────────────────────────────────────────────

class StepStatus(str, Enum):
    """Status of a pipeline step."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    FAILED = "failed"


class StepResult(BaseModel):
    """Metadata about a single pipeline step execution."""

    step_name: str = Field(..., min_length=1)
    status: StepStatus = StepStatus.PENDING
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_message: str | None = None
    retry_count: int = Field(default=0, ge=0)
    duration_ms: float = Field(default=0.0, ge=0.0)


# ── Debug Trace Events ─────────────────────────────────────────────────────

class RunEvent(BaseModel):
    """A structured event emitted during a pipeline run.

    These events are rendered into the HTML report to make runs debuggable
    without digging through logs or external tracing systems.
    """

    ts: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    step: str = Field(..., min_length=1)  # search/fetch/summarize/tts/pipeline
    kind: str = Field(..., min_length=1)  # e.g. url_visit, model_messages, error
    message: str = Field(..., min_length=1)
    data: dict = Field(default_factory=dict)


# ── Usage & Cost Tracking ──────────────────────────────────────────────────

class UsageRecord(BaseModel):
    """Token usage and estimated cost for a single LLM (or TTS) call.

    Costs are *estimated* from a configurable price table (see
    `config.pricing`) and the token/character counts reported by the model.
    """

    step_name: str = Field(..., min_length=1)
    model_id: str = Field(..., min_length=1)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    requests: int = Field(default=0, ge=0)
    characters: int = Field(
        default=0, ge=0, description="Characters synthesized (TTS only)"
    )
    cost_usd: float = Field(default=0.0, ge=0.0)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens
