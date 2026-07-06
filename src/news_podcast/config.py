"""Configuration management.

Loads config from a YAML file and overrides model IDs from
environment variables. Secrets (like the OpenRouter API key) are
always read from the environment, never from the config file.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

import httpx
import yaml
from pydantic import BaseModel, Field

from .cost import PricingConfig
from .logging_config import LoggingConfig
from .schema import NewsSource

if TYPE_CHECKING:
    from .agents import PipelineDeps


# ── Default step prompts ───────────────────────────────────────────────────
# These are the built-in prompts used when `prompts:` is not overridden in
# config.yaml. Edit them in config.yaml to tweak behaviour without touching code.

DEFAULT_SUMMARIZE_SYSTEM_PROMPT = (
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
)

# Placeholders: {today}, {articles_text}
DEFAULT_SUMMARIZE_USER_TEMPLATE = (
    "Today is {today}. Create a news podcast script from these articles.\n\n"
    "{articles_text}"
)

# Placeholders: {index}, {title}, {source_name}, {url}, {content}
DEFAULT_SUMMARIZE_ARTICLE_TEMPLATE = (
    "\n--- ARTICLE {index} ---\n"
    "Title: {title}\nSource: {source_name}\nURL: {url}\n"
    "Content:\n{content}\n"
)


# ── Configuration sub-models ───────────────────────────────────────────────

class SummarizePrompts(BaseModel):
    """Prompts for the summarize step (the only LLM-driven pipeline step).

    ``user_prompt_template`` supports the ``{today}`` and ``{articles_text}``
    placeholders. ``article_template`` supports ``{index}``, ``{title}``,
    ``{source_name}``, ``{url}`` and ``{content}``. Placeholders are substituted
    literally (not via ``str.format``), so article text containing braces is safe.
    """

    system_prompt: str = Field(default=DEFAULT_SUMMARIZE_SYSTEM_PROMPT)
    user_prompt_template: str = Field(default=DEFAULT_SUMMARIZE_USER_TEMPLATE)
    article_template: str = Field(default=DEFAULT_SUMMARIZE_ARTICLE_TEMPLATE)


class PromptsConfig(BaseModel):
    """Editable prompts for each LLM-driven pipeline step.

    Only the summarize step uses an LLM; search, fetch and TTS are deterministic
    and have no prompts.
    """

    summarize: SummarizePrompts = Field(default_factory=SummarizePrompts)

class RetryConfig(BaseModel):
    """Retry behaviour for pipeline steps."""

    max_retries: int = Field(default=3, ge=0, le=10)
    backoff_base_seconds: float = Field(default=2.0, ge=0.1)


class ScheduleConfig(BaseModel):
    """Scheduler configuration."""

    cron_expression: str = Field(default="0 7 * * *", description="Cron expression for scheduling")
    enabled: bool = True


class OutputConfig(BaseModel):
    """Output file configuration."""

    directory: str = "output"
    filename_pattern: str = "news_podcast_{date}.mp3"
    report_filename_pattern: str = Field(
        default="report_{date}.html",
        description="Pattern for HTML trace/cost report filename",
    )


class ModelIds(BaseModel):
    """Model identifiers for each pipeline step.

    These use OpenRouter's provider/model format, e.g.:
        - google/gemini-2.5-flash
        - anthropic/claude-sonnet-4.6
        - microsoft/mai-voice-2

    Search/discovery is deterministic (RSS, scraping, Serper) and uses no LLM,
    so there is no ``search`` model here.
    """

    fetch: str = Field(..., description="Model for content extraction")
    summarize: str = Field(..., description="Model for summarization and script writing")
    tts: str = Field(..., description="TTS model ID, e.g. microsoft/mai-voice-2")
    tts_voice: str = Field(default="alloy", description="TTS voice name")


class SearchConfig(BaseModel):
    """Web search (Serper) configuration."""

    max_results_per_source: int = Field(default=5, ge=1, le=20)
    max_articles_total: int = Field(
        default=0,
        ge=0,
        le=100,
        description="If >0, cap total number of articles processed per run (after search).",
    )
    max_age_hours: int = Field(
        default=36,
        ge=1,
        le=168,
        description="Only keep stories newer than this window when dates are available.",
    )


class HistoryConfig(BaseModel):
    """History-based deduplication to avoid repeating stories."""

    enabled: bool = True
    days: int = Field(default=7, ge=1, le=30)
    file: str = Field(
        default="output/history.jsonl",
        description="JSONL file storing recent run story URLs/titles.",
    )


class FetchConfig(BaseModel):
    """Article fetch configuration."""

    max_content_length: int = Field(default=8000, ge=500)


class ObservabilityConfig(BaseModel):
    """Pydantic Logfire observability configuration."""

    logfire_enabled: bool = Field(
        default=True,
        description="Instrument the run with Logfire (sends only if a token is present)",
    )
    service_name: str = Field(default="news-podcast")
    send_to_logfire: str = Field(
        default="if-token-present",
        description="Logfire send mode: 'if-token-present', True, or False",
    )


class TTSConfig(BaseModel):
    """TTS provider configuration.

    - openrouter: uses OpenRouter `/audio/speech` (model + voice in `model_ids`)
    - replicate: uses Replicate `POST /v1/predictions` (version + voice_id here)
    """

    provider: str = Field(default="openrouter", description="openrouter | replicate")
    replicate_version: str = Field(
        default="minimax/speech-2.6-turbo",
        description="Replicate model identifier or version string",
    )
    replicate_voice_id: str = Field(
        default="English_Insightful_Speaker",
        description="Replicate voice_id for the chosen model",
    )
    replicate_audio_format: str = Field(default="mp3", description="mp3|wav|flac|pcm")


# ── Top-level application config ──────────────────────────────────────────

class AppConfig(BaseModel):
    """Top-level application configuration."""

    news_sources: list[NewsSource] = Field(default_factory=list)
    model_ids: ModelIds
    prompts: PromptsConfig = Field(default_factory=PromptsConfig)
    search: SearchConfig = Field(default_factory=SearchConfig)
    history: HistoryConfig = Field(default_factory=HistoryConfig)
    fetch: FetchConfig = Field(default_factory=FetchConfig)
    tts: TTSConfig = Field(default_factory=TTSConfig)
    pricing: PricingConfig = Field(default_factory=PricingConfig)
    observability: ObservabilityConfig = Field(default_factory=ObservabilityConfig)
    retry: RetryConfig = Field(default_factory=RetryConfig)
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)

    @classmethod
    def from_yaml(cls, path: Path) -> AppConfig:
        """Load configuration from a YAML file.

        Model IDs can be overridden via environment variables:
            NEWS_PODCAST_MODEL_FETCH=google/gemini-2.5-flash
            NEWS_PODCAST_MODEL_SUMMARIZE=anthropic/claude-sonnet-4.6

        Args:
            path: Path to config.yaml.

        Returns:
            Validated AppConfig instance.

        Raises:
            FileNotFoundError: If the config file does not exist.
            ValidationError: If the config fails validation.
        """
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {path}")

        with open(path) as f:
            data = yaml.safe_load(f) or {}

        # Apply environment variable overrides for model IDs
        model_ids = data.get("model_ids", {})
        for field_name in ModelIds.model_fields:
            env_var = f"NEWS_PODCAST_MODEL_{field_name.upper()}"
            if env_var in os.environ:
                model_ids[field_name] = os.environ[env_var]
        data["model_ids"] = model_ids

        return cls.model_validate(data)

    def get_openrouter_api_key(self) -> str:
        """Get the OpenRouter API key from environment.

        Returns:
            The API key.

        Raises:
            ValueError: If OPENROUTER_API_KEY is not set.
        """
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise ValueError(
                "OPENROUTER_API_KEY environment variable is not set. "
                "Copy .env.example to .env and add your key."
            )
        return key

    def get_serper_api_key(self) -> str:
        """Get the Serper API key from the environment.

        Raises:
            ValueError: If SERPER_API_KEY is not set.
        """
        key = os.environ.get("SERPER_API_KEY")
        if not key:
            raise ValueError(
                "SERPER_API_KEY environment variable is not set. "
                "Add it to your .env file (get a key at https://serper.dev)."
            )
        return key

    def to_pipeline_deps(self) -> PipelineDeps:
        """Convert config to the PipelineDeps injected into agents."""
        from pydantic_ai.models.openrouter import OpenRouterModel
        from pydantic_ai.providers.openrouter import OpenRouterProvider

        from .agents import PipelineDeps

        api_key = self.get_openrouter_api_key()
        serper_key = self.get_serper_api_key()
        replicate_token = os.environ.get("REPLICATE_API_TOKEN", "")

        http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(120.0),
            transport=httpx.AsyncHTTPTransport(retries=2),
        )
        provider = OpenRouterProvider(api_key=api_key, http_client=http_client)

        return PipelineDeps(
            http_client=http_client,
            openrouter_api_key=api_key,
            openrouter_base_url="https://openrouter.ai/api/v1",
            openrouter_http_referer=os.environ.get("OPENROUTER_HTTP_REFERER", ""),
            openrouter_app_title=os.environ.get("OPENROUTER_APP_TITLE", ""),
            serper_api_key=serper_key,
            pricing=self.pricing,
            summarize_model=OpenRouterModel(self.model_ids.summarize, provider=provider),
            summarize_model_id=self.model_ids.summarize,
            summarize_system_prompt=self.prompts.summarize.system_prompt,
            summarize_user_prompt_template=self.prompts.summarize.user_prompt_template,
            summarize_article_template=self.prompts.summarize.article_template,
            max_results_per_source=self.search.max_results_per_source,
            max_articles_total=self.search.max_articles_total,
            max_age_hours=self.search.max_age_hours,
            history_enabled=self.history.enabled,
            history_days=self.history.days,
            history_file=self.history.file,
            fetch_max_content_length=self.fetch.max_content_length,
            tts_provider=self.tts.provider,
            replicate_api_token=replicate_token,
            replicate_version=self.tts.replicate_version,
            replicate_voice_id=self.tts.replicate_voice_id,
            replicate_audio_format=self.tts.replicate_audio_format,
            tts_model_id=self.model_ids.tts,
            tts_voice=self.model_ids.tts_voice,
        )
