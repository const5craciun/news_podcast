"""Pydantic Logfire instrumentation.

Configures Logfire and instruments PydanticAI agents + httpx so every model
call, tool call, and HTTP request is traced. By default this only *sends* data
when a Logfire token is present (``LOGFIRE_TOKEN`` env var), so it is safe to
leave enabled in local development.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import ObservabilityConfig

logger = logging.getLogger(__name__)

_configured = False


def setup_observability(config: ObservabilityConfig) -> None:
    """Configure Logfire and instrument PydanticAI + httpx.

    Safe to call multiple times; configuration only runs once.
    """
    global _configured
    if _configured or not config.logfire_enabled:
        return

    try:
        import logfire
    except ImportError:
        logger.warning("logfire is not installed; skipping observability setup")
        return

    send_mode: bool | str
    raw = config.send_to_logfire
    if isinstance(raw, str) and raw.lower() in {"true", "false"}:
        send_mode = raw.lower() == "true"
    else:
        send_mode = raw

    logfire.configure(
        service_name=config.service_name,
        send_to_logfire=send_mode,
        console=False,
    )
    logfire.instrument_pydantic_ai()
    try:
        logfire.instrument_httpx(capture_all=True)
    except Exception as e:  # httpx instrumentation is best-effort
        logger.debug("Could not instrument httpx: %s", e)

    _configured = True
    logger.info("Logfire observability configured", extra={"service": config.service_name})
