"""Tests for configuration loading and validation."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from news_podcast.config import AppConfig, ModelIds


class TestModelIds:
    def test_valid_model_ids(self) -> None:
        model_ids = ModelIds(
            fetch="google/gemini-2.5-flash",
            summarize="anthropic/claude-sonnet-4.6",
            tts="microsoft/mai-voice-2",
        )
        assert model_ids.fetch == "google/gemini-2.5-flash"

    def test_default_voice(self) -> None:
        model_ids = ModelIds(
            fetch="g/x",
            summarize="g/x",
            tts="g/x",
        )
        assert model_ids.tts_voice == "alloy"


class TestAppConfig:
    def test_from_yaml_basic(self, tmp_path: Path) -> None:
        config_data = {
            "news_sources": [
                {
                    "name": "Test",
                    "url": "https://example.com",
                    "search_query": "site:example.com",
                }
            ],
            "model_ids": {
                "fetch": "g/x",
                "summarize": "g/x",
                "tts": "g/x",
            },
        }
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.dump(config_data))

        config = AppConfig.from_yaml(config_path)
        assert len(config.news_sources) == 1
        assert config.news_sources[0].name == "Test"

    def test_env_var_override_model(self, tmp_path: Path, monkeypatch) -> None:
        config_data = {
            "model_ids": {
                "fetch": "g/x",
                "summarize": "g/x",
                "tts": "g/x",
            },
        }
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.dump(config_data))

        monkeypatch.setenv("NEWS_PODCAST_MODEL_FETCH", "google/gemini-2.5-flash")

        config = AppConfig.from_yaml(config_path)
        assert config.model_ids.fetch == "google/gemini-2.5-flash"

    def test_missing_api_key(self, tmp_path: Path, monkeypatch) -> None:
        config_data = {
            "model_ids": {
                "fetch": "g/x",
                "summarize": "g/x",
                "tts": "g/x",
            },
        }
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.dump(config_data))

        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

        config = AppConfig.from_yaml(config_path)
        with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
            config.get_openrouter_api_key()

    def test_default_config_values(self, tmp_path: Path) -> None:
        config_data = {
            "model_ids": {
                "fetch": "g/x",
                "summarize": "g/x",
                "tts": "g/x",
            },
        }
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.dump(config_data))

        config = AppConfig.from_yaml(config_path)
        assert config.retry.max_retries == 3
        assert config.output.directory == "output"
        assert config.logging.level == "INFO"
