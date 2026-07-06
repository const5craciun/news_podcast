"""Pipeline agents package.

Each agent is a PydanticAI Agent that performs one step of the pipeline.
All agents share the PipelineDeps dependency for configuration injection.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from ..cost import PricingConfig


@dataclass
class PipelineDeps:
    """Dependencies injected into all agents via RunContext.

    This carries the HTTP client, API credentials, model selections, and the
    pricing table so each agent can be configured independently and report its
    own cost.
    """

    http_client: httpx.AsyncClient
    openrouter_api_key: str
    openrouter_base_url: str  # "https://openrouter.ai/api/v1"
    openrouter_http_referer: str = ""
    openrouter_app_title: str = ""
    serper_api_key: str = ""
    pricing: PricingConfig | None = None
    summarize_model: Any = field(default=None)     # OpenRouterModel instance
    summarize_model_id: str = ""                     # e.g. "anthropic/claude-sonnet-4.6"
    # Prompts for the summarize step (sourced from config `prompts:` section)
    summarize_system_prompt: str = ""
    summarize_user_prompt_template: str = ""         # placeholders: {today}, {articles_text}
    summarize_article_template: str = ""             # placeholders: {index}, {title}, {source_name}, {url}, {content}
    max_results_per_source: int = 5
    max_articles_total: int = 0
    max_age_hours: int = 36
    history_enabled: bool = True
    history_days: int = 7
    history_file: str = "output/history.jsonl"
    fetch_max_content_length: int = 8000
    tts_provider: str = "openrouter"  # openrouter | replicate
    replicate_api_token: str = ""
    replicate_version: str = "minimax/speech-2.6-turbo"
    replicate_voice_id: str = "English_Insightful_Speaker"
    replicate_audio_format: str = "mp3"
    tts_model_id: str = ""                         # e.g. "microsoft/mai-voice-2"
    tts_voice: str = "alloy"                       # e.g. "en-US-Harper:MAI-Voice-2"


from .fetch_agent import run_fetch  # noqa: E402
from .search_agent import run_search  # noqa: E402
from .summarize_agent import run_summarize  # noqa: E402
from .tts_agent import run_tts  # noqa: E402

__all__ = ["PipelineDeps", "run_search", "run_fetch", "run_summarize", "run_tts"]
