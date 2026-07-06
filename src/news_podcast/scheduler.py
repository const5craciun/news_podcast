"""Scheduler — runs the pipeline on a cron schedule.

Supports both an in-process cron loop (for development/simple deployments)
and system crontab integration via the CLI run command.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import datetime, timezone

from croniter import croniter

from .config import AppConfig
from .pipeline import NewsPipeline

logger = logging.getLogger(__name__)


class PipelineScheduler:
    """Long-running scheduler that executes the pipeline on a cron schedule."""

    def __init__(self, config: AppConfig) -> None:
        """Initialize the scheduler.

        Args:
            config: Application configuration with schedule settings.
        """
        self.config = config
        self._stop_event = asyncio.Event()

    async def run_forever(self) -> None:
        """Start the scheduler loop. Runs until interrupted.

        Calculates the next run time based on the cron expression,
        sleeps until then, executes the pipeline, and repeats.
        """
        if not self.config.schedule.enabled:
            logger.info("Schedule is disabled. Exiting.")
            return

        cron_expr = self.config.schedule.cron_expression
        cron = croniter(cron_expr, datetime.now(timezone.utc))

        logger.info(
            "Scheduler started",
            extra={"cron_expression": cron_expr},
        )

        # Set up signal handlers for graceful shutdown
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, self._stop_event.set)
            except NotImplementedError:
                pass  # Signal handlers not available on this platform

        while not self._stop_event.is_set():
            now = datetime.now(timezone.utc)
            next_run = cron.get_next(datetime, now)
            wait_seconds = max((next_run - now).total_seconds(), 0)

            logger.info(
                "Next pipeline run scheduled",
                extra={
                    "next_run": next_run.isoformat(),
                    "wait_seconds": round(wait_seconds, 0),
                },
            )

            try:
                # Wait until next run or stop signal
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=wait_seconds,
                )
                logger.info("Stop signal received. Shutting down scheduler.")
                break
            except asyncio.TimeoutError:
                # Timeout means it's time to run
                pass

            if not self._stop_event.is_set():
                await self._execute_pipeline()

        logger.info("Scheduler stopped.")

    async def _execute_pipeline(self) -> None:
        """Execute one pipeline run and log the result."""
        logger.info("Scheduled pipeline execution starting")
        pipeline = NewsPipeline(self.config)
        try:
            state = await pipeline.run()
            if state.audio_output:
                logger.info(
                    "Scheduled run produced podcast",
                    extra={"file": state.audio_output.file_path},
                )
            else:
                logger.info("Scheduled run: no news found")
        except Exception as e:
            logger.error(
                "Scheduled pipeline run failed",
                extra={"error": str(e)},
                exc_info=True,
            )
        finally:
            await pipeline.close()


def start_scheduler(config: AppConfig) -> None:
    """Convenience function to start the scheduler (blocking).

    Args:
        config: Application configuration.
    """
    scheduler = PipelineScheduler(config)
    try:
        asyncio.run(scheduler.run_forever())
    except KeyboardInterrupt:
        logger.info("Scheduler interrupted by user.")
