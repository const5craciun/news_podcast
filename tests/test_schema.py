"""Tests for the Pydantic schemas in ``news_podcast.schema`` — data integrity."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from news_podcast.schema import (
    ArticleSummary,
    AudioOutput,
    FetchedArticle,
    FetchedArticles,
    NewsSource,
    PodcastScript,
    SearchResultItem,
    SearchResults,
    StepResult,
    StepStatus,
)


class TestNewsSource:
    def test_valid_source(self) -> None:
        source = NewsSource(
            name="Test",
            url="https://example.com/news",
            search_query="site:example.com",
        )
        assert str(source.url) == "https://example.com/news"

    def test_invalid_url(self) -> None:
        with pytest.raises(ValidationError):
            NewsSource(name="Test", url="not-a-url", search_query="test")


class TestSearchResultItem:
    def test_valid_item(self) -> None:
        item = SearchResultItem(
            title="Test Article",
            url="https://example.com/1",
            snippet="A test snippet",
            source_name="Test Source",
        )
        assert item.title == "Test Article"

    def test_empty_title_fails(self) -> None:
        with pytest.raises(ValidationError):
            SearchResultItem(
                title="",
                url="https://example.com/1",
                snippet="snip",
                source_name="src",
            )


class TestSearchResults:
    def test_auto_total_found(self) -> None:
        items = [
            SearchResultItem(
                title="A", url="https://a.com", snippet="s", source_name="x"
            ),
            SearchResultItem(
                title="B", url="https://b.com", snippet="s", source_name="x"
            ),
        ]
        results = SearchResults(items=items)
        assert results.total_found == 2

    def test_empty_defaults(self) -> None:
        results = SearchResults()
        assert results.items == []
        assert results.total_found == 0


class TestFetchedArticle:
    def test_auto_word_count(self) -> None:
        article = FetchedArticle(
            title="Test",
            url="https://example.com",
            content="one two three four five six seven eight nine ten " * 6,
            source_name="Test",
        )
        assert article.word_count == 60

    def test_content_too_short_fails(self) -> None:
        with pytest.raises(ValidationError):
            FetchedArticle(
                title="T",
                url="https://e.com",
                content="short",  # < 50 chars
                source_name="s",
            )


class TestFetchedArticles:
    def test_with_errors(self) -> None:
        articles = FetchedArticles(
            articles=[],
            fetch_errors=["Failed to fetch URL1", "Timeout on URL2"],
        )
        assert len(articles.fetch_errors) == 2


class TestArticleSummary:
    def test_valid_summary(self) -> None:
        summary = ArticleSummary(
            title="Test",
            source_name="Test",
            url="https://e.com",
            summary="This is a valid summary of the article that is long enough.",
            key_points=["Point 1", "Point 2"],
            relevance_score=0.8,
        )
        assert len(summary.key_points) == 2

    def test_relevance_out_of_range(self) -> None:
        with pytest.raises(ValidationError):
            ArticleSummary(
                title="T",
                source_name="S",
                url="https://e.com",
                summary="Long enough summary here yes it is long enough.",
                relevance_score=1.5,
            )

    def test_too_many_key_points(self) -> None:
        with pytest.raises(ValidationError):
            ArticleSummary(
                title="T",
                source_name="S",
                url="https://e.com",
                summary="Long enough summary here yes indeed it is long enough.",
                key_points=["1", "2", "3", "4", "5", "6"],  # 6 > max 5
            )


class TestPodcastScript:
    def test_valid_script(self) -> None:
        summary = ArticleSummary(
            title="News",
            source_name="Src",
            url="https://e.com",
            summary="A summary that is long enough to pass validation here.",
        )
        script = PodcastScript(
            intro="Welcome to the daily news podcast. Here is what's happening today.",
            segments=[summary],
            outro="Thanks for listening. Join us tomorrow for more updates.",
            full_text="Welcome to the daily news podcast. Here is what's happening today. "
            "Story 1: A summary that is long enough to pass validation here. "
            "Thanks for listening. Join us tomorrow for more updates.",
        )
        assert script.total_articles == 1
        assert len(script.full_text) >= 50


class TestAudioOutput:
    def test_valid_output(self) -> None:
        output = AudioOutput(
            file_path="output/podcast.mp3",
            duration_seconds=120.5,
            file_size_bytes=1_000_000,
        )
        assert output.file_path == "output/podcast.mp3"


class TestStepResult:
    def test_completed_step(self) -> None:
        now = datetime.now(timezone.utc)
        result = StepResult(
            step_name="search",
            status=StepStatus.COMPLETED,
            started_at=now,
            completed_at=now,
            duration_ms=1500.0,
        )
        assert result.status == StepStatus.COMPLETED

    def test_failed_step(self) -> None:
        result = StepResult(
            step_name="fetch",
            status=StepStatus.FAILED,
            error_message="Connection timeout",
            retry_count=3,
        )
        assert result.error_message == "Connection timeout"
        assert result.retry_count == 3
