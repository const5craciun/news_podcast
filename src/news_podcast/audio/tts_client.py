"""OpenRouter TTS client — converts text to speech via REST API.

This is a direct HTTP client, not a PydanticAI agent. TTS is a
deterministic text-to-audio transformation with no LLM reasoning
involved, so a direct API call is simpler and more efficient.
"""

from __future__ import annotations

import logging
from pathlib import Path

import httpx

from ..schema import AudioOutput

logger = logging.getLogger(__name__)


class TTSClient:
    """Direct REST client for OpenRouter TTS (proxies OpenAI TTS models).

    Makes POST requests to OpenRouter's /audio/speech endpoint to convert
    text into MP3 audio files.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model_id: str,
        voice: str = "alloy",
        http_referer: str = "",
        app_title: str = "",
    ) -> None:
        """Initialize the TTS client.

        Args:
            api_key: OpenRouter API key.
            base_url: OpenRouter base URL.
            model_id: TTS model ID (e.g., 'microsoft/mai-voice-2').
            voice: Voice name (alloy, echo, fable, nova, onyx, shimmer).
        """
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.voice = voice
        self.http_referer = http_referer
        self.app_title = app_title

    async def generate_speech(
        self,
        text: str,
        output_path: Path,
        http_client: httpx.AsyncClient | None = None,
    ) -> AudioOutput:
        """Send text to OpenRouter TTS endpoint and save the MP3 response.

        Args:
            text: The full text to convert to speech.
            output_path: Where to save the MP3 file.
            http_client: Optional shared HTTP client.

        Returns:
            AudioOutput with file path and metadata.

        Raises:
            httpx.HTTPStatusError: If the API returns an error.
        """
        logger.info(
            "Generating TTS audio",
            extra={
                "model": self.model_id,
                "voice": self.voice,
                "text_length": len(text),
            },
        )

        client = http_client or httpx.AsyncClient(timeout=120.0)
        own_client = http_client is None

        try:
            response = await client.post(
                f"{self.base_url}/audio/speech",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    **({"HTTP-Referer": self.http_referer} if self.http_referer else {}),
                    **({"X-OpenRouter-Title": self.app_title} if self.app_title else {}),
                },
                json={
                    "model": self.model_id,
                    "input": text,
                    "voice": self.voice,
                    # OpenRouter defaults to PCM; this project expects MP3 bytes on disk.
                    "response_format": "mp3",
                },
            )
            if response.status_code >= 400:
                body = response.text[:500]
                logger.error(
                    "TTS API error response",
                    extra={"status": response.status_code, "body": body},
                )
            response.raise_for_status()

            # Ensure output directory exists
            output_path.parent.mkdir(parents=True, exist_ok=True)

            # Write the MP3 file
            output_path.write_bytes(response.content)

            file_size = len(response.content)

            # Estimate duration (rough: MP3 ~16KB/s at 128kbps)
            estimated_duration = file_size / (128_000 / 8) if file_size > 0 else 0.0

            logger.info(
                "TTS audio generated",
                extra={
                    "file_path": str(output_path),
                    "file_size_bytes": file_size,
                    "estimated_duration_s": round(estimated_duration, 1),
                },
            )

            return AudioOutput(
                file_path=str(output_path),
                duration_seconds=round(estimated_duration, 1),
                file_size_bytes=file_size,
            )

        finally:
            if own_client:
                await client.aclose()
