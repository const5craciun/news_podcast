"""CLI entry point for News Podcast AI.

Provides two commands:
    run      — Execute the pipeline once immediately.
    schedule — Start the cron-based scheduler loop.

Usage:
    news-podcast run
    news-podcast run --sources "Anthropic News" "SpaceX"
    news-podcast schedule
    news-podcast schedule --config my_config.yaml
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

import typer
from dotenv import load_dotenv

from .config import AppConfig
from .logging_config import setup_logging
from .observability import setup_observability
from .pipeline import NewsPipeline
from .scheduler import start_scheduler

load_dotenv()

app = typer.Typer(
    name="news-podcast",
    help="Generate daily news podcasts from configured sources.",
    add_completion=False,
)


@app.command()
def run(
    config_path: Path = typer.Option(
        "config.yaml",
        "--config",
        "-c",
        help="Path to YAML configuration file",
        exists=True,
    ),
    sources: list[str] | None = typer.Option(
        None,
        "--sources",
        "-s",
        help="Filter to specific news sources by name",
    ),
    max_articles: int = typer.Option(
        0,
        "--max-articles",
        help="Limit total number of articles processed (0 = unlimited).",
        min=0,
        max=100,
    ),
) -> None:
    """Run the news-to-podcast pipeline once.

    Fetches the latest news from all configured sources, summarizes them
    into a podcast script, and generates an MP3 audio file.

    Examples:
        news-podcast run
        news-podcast run -s "Anthropic News" -s "SpaceX"
        news-podcast run --config production.yaml
    """
    try:
        config = AppConfig.from_yaml(config_path)
    except FileNotFoundError:
        typer.echo(f"Error: Config file not found: {config_path}", err=True)
        typer.echo("Create a config.yaml file (see .env.example for setup)", err=True)
        raise typer.Exit(code=1)
    except Exception as e:
        typer.echo(f"Error loading config: {e}", err=True)
        raise typer.Exit(code=1)

    # Validate API keys are set
    try:
        _ = config.get_openrouter_api_key()
        _ = config.get_serper_api_key()
    except ValueError as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1)

    setup_logging(config.logging)
    setup_observability(config.observability)

    # Apply a global limit after search (useful for running “one piece of news”)
    if max_articles and max_articles > 0:
        config.search.max_articles_total = max_articles
        # IMPORTANT: don't cap discovery to the same number as the final limit.
        # We need extra candidates so history-based dedupe can drop repeats
        # and still leave some fresh stories.
        config.search.max_results_per_source = min(
            20, max(config.search.max_results_per_source, max_articles * 5)
        )

    # Filter sources if requested
    if sources:
        available_sources = [s.name for s in config.news_sources]
        config.news_sources = [
            s for s in config.news_sources if s.name in sources
        ]
        if not config.news_sources:
            typer.echo(
                f"No matching sources found. Available: "
                f"{', '.join(available_sources)}",
                err=True,
            )
            raise typer.Exit(code=1)

    typer.echo(f"Running pipeline for sources: {[s.name for s in config.news_sources]}")
    typer.echo("-" * 50)

    pipeline = NewsPipeline(config)

    async def _run() -> None:
        try:
            state = await pipeline.run()

            typer.echo("\n" + "=" * 50)
            typer.echo("PIPELINE RESULTS")
            typer.echo("=" * 50)

            for step_name, step_result in state.steps.items():
                icon = {
                    "completed": "✅",
                    "failed": "❌",
                    "skipped": "⏭️",
                    "pending": "⏳",
                    "running": "🔄",
                }.get(step_result.status.value, "❓")

                typer.echo(
                    f"  {icon} {step_name}: {step_result.status.value}"
                    + (
                        f" ({step_result.duration_ms:.0f}ms)"
                        if step_result.duration_ms
                        else ""
                    )
                )
                if step_result.error_message:
                    typer.echo(f"     Error: {step_result.error_message}")

            typer.echo("-" * 50)

            # Show report path
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            report_filename = config.output.report_filename_pattern.replace(
                "{date}", today
            )
            report_path = Path(config.output.directory) / report_filename
            typer.echo(f"\n📊 Report: {report_path}")
            typer.echo(
                f"💰 Est. cost: ${state.total_cost_usd:.4f} "
                f"({state.total_tokens:,} tokens)"
            )

            if state.audio_output:
                typer.echo("\n🎙️  Podcast generated!")
                typer.echo(
                    f"   File: {state.audio_output.file_path}"
                )
                typer.echo(
                    f"   Size: {state.audio_output.file_size_bytes:,} bytes"
                )
                typer.echo(
                    f"   Duration: ~{state.audio_output.duration_seconds:.0f} seconds"
                )
            elif not state.has_news:
                typer.echo("\n📭 No news found today. No podcast generated.")
            else:
                failed = state.failed_steps
                typer.echo(
                    f"\n⚠️  Pipeline incomplete. "
                    f"{len(failed)} step(s) failed."
                )

        finally:
            await pipeline.close()

    asyncio.run(_run())


@app.command()
def schedule(
    config_path: Path = typer.Option(
        "config.yaml",
        "--config",
        "-c",
        help="Path to YAML configuration file",
        exists=True,
    ),
) -> None:
    """Start the cron-based scheduler.

    Runs the pipeline automatically on the schedule defined in config.yaml.
    Press Ctrl+C to stop.

    Example:
        news-podcast schedule
    """
    try:
        config = AppConfig.from_yaml(config_path)
    except Exception as e:
        typer.echo(f"Error loading config: {e}", err=True)
        raise typer.Exit(code=1)

    try:
        _ = config.get_openrouter_api_key()
        _ = config.get_serper_api_key()
    except ValueError as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1)

    setup_logging(config.logging)
    setup_observability(config.observability)

    if not config.schedule.enabled:
        typer.echo(
            "Schedule is disabled in config. Set schedule.enabled: true to use the scheduler."
        )
        raise typer.Exit(code=0)

    typer.echo(
        f"Starting scheduler with cron: {config.schedule.cron_expression}"
    )
    typer.echo("Press Ctrl+C to stop.\n")

    start_scheduler(config)


def main() -> None:
    """Entry point for console_scripts."""
    app()


if __name__ == "__main__":
    main()
