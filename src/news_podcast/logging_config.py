"""Structured logging configuration for production observability.

Supports both JSON (for log aggregation) and console (for development)
output formats. All log entries include a run_id for correlation.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from pydantic import BaseModel


class LoggingConfig(BaseModel):
    """Logging configuration model."""

    level: str = "INFO"
    format: str = "json"  # "json" or "console"
    file: str | None = None


class _RunIdFilter(logging.Filter):
    """Inject run_id into log records when available."""

    def __init__(self) -> None:
        super().__init__()
        self._run_id: str | None = None

    def set_run_id(self, run_id: str) -> None:
        self._run_id = run_id

    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = self._run_id or "-"
        return True


_run_id_filter = _RunIdFilter()


def get_run_id_filter() -> _RunIdFilter:
    """Get the global run-id filter so the pipeline can set the current run."""
    return _run_id_filter


def setup_logging(config: LoggingConfig) -> None:
    """Configure the root logger for news_podcast.

    Args:
        config: Logging configuration from AppConfig.
    """
    root = logging.getLogger("news_podcast")
    root.setLevel(getattr(logging, config.level.upper(), logging.INFO))

    # Remove existing handlers to avoid duplicates on re-config
    root.handlers.clear()

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.addFilter(_run_id_filter)

    if config.format == "json":
        try:
            from pythonjsonlogger import jsonlogger

            console.setFormatter(
                jsonlogger.JsonFormatter(
                    "%(asctime)s %(name)s %(levelname)s %(message)s %(run_id)s",
                    timestamp=True,
                )
            )
        except ImportError:
            # Fallback if python-json-logger is not installed
            console.setFormatter(
                logging.Formatter(
                    "%(asctime)s [%(levelname)s] %(name)s [run=%(run_id)s]: %(message)s"
                )
            )
    else:
        console.setFormatter(
            logging.Formatter(
                "%(asctime)s [%(levelname)s] %(name)s [run=%(run_id)s]: %(message)s"
            )
        )

    root.addHandler(console)

    # File handler (optional)
    if config.file:
        file_path = Path(config.file)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(str(file_path))
        fh.addFilter(_run_id_filter)
        fh.setFormatter(
            logging.Formatter(
                "%(asctime)s [%(levelname)s] %(name)s [run=%(run_id)s]: %(message)s"
            )
        )
        root.addHandler(fh)
