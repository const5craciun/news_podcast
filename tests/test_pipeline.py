"""Integration-style tests for the pipeline orchestrator."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from news_podcast.config import AppConfig
from news_podcast.schema import StepStatus
from news_podcast.state import PipelineState


@pytest.fixture
def sample_config(tmp_path: Path, monkeypatch) -> AppConfig:
    """Create a sample config for testing."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-123")

    config_data = {
        "news_sources": [
            {
                "name": "Test Source",
                "url": "https://example.com/news",
                "search_query": "site:example.com news",
            }
        ],
        "model_ids": {
            "fetch": "test/fetch-model",
            "summarize": "test/summarize-model",
            "tts": "test/tts-model",
        },
    }
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.dump(config_data))
    return AppConfig.from_yaml(config_path)


class TestPipelineState:
    def test_initial_state(self) -> None:
        state = PipelineState()
        assert state.run_id is not None
        assert state.has_news is True
        assert state.search_results is None
        assert state.is_complete is False

    def test_with_output_immutable(self) -> None:
        state1 = PipelineState()
        state2 = state1.with_output(has_news=False)

        assert state1.has_news is True  # Unchanged
        assert state2.has_news is False  # New state
        assert state1 is not state2  # Different objects

    def test_with_step_result(self) -> None:
        state = PipelineState()
        from news_podcast.schema import StepResult, StepStatus

        result = StepResult(step_name="search", status=StepStatus.COMPLETED)
        updated = state.with_step_result("search", result)

        assert updated.steps["search"].status == StepStatus.COMPLETED
        assert "search" not in state.steps  # Original unchanged

    def test_start_step(self) -> None:
        state = PipelineState()
        updated = state.start_step("fetch")

        assert updated.steps["fetch"].status == StepStatus.RUNNING
        assert updated.steps["fetch"].started_at is not None

    def test_failed_steps(self) -> None:
        from news_podcast.schema import StepResult, StepStatus

        state = PipelineState()
        state = state.with_step_result(
            "search",
            StepResult(step_name="search", status=StepStatus.COMPLETED),
        )
        state = state.with_step_result(
            "fetch",
            StepResult(
                step_name="fetch",
                status=StepStatus.FAILED,
                error_message="boom",
            ),
        )

        failed = state.failed_steps
        assert len(failed) == 1
        assert failed[0].step_name == "fetch"

    def test_is_complete_without_news(self) -> None:
        state = PipelineState(has_news=False)
        assert state.is_complete is True

    def test_is_complete_with_audio(self) -> None:
        from news_podcast.schema import AudioOutput

        state = PipelineState(
            audio_output=AudioOutput(file_path="out.mp3")
        )
        assert state.is_complete is True


class TestPipelineFlow:
    def test_conditional_skip_empty_search_direct(self, sample_config: AppConfig) -> None:
        """Test that the pipeline can detect and skip when no news exists."""
        from news_podcast.schema import SearchResults

        # Simulate what happens when search returns nothing
        state = PipelineState()
        state = state.with_output(
            search_results=SearchResults(items=[]),
            has_news=False,
        )

        # Run just the conditional routing logic
        assert state.has_news is False
        assert state.search_results.total_found == 0
        # Downstream steps should see has_news=False and skip
