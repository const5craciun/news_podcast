"""Replicate TTS client.

Uses Replicate's HTTP API (`POST /v1/predictions`) to run a TTS model and
download the resulting audio file.

Docs: https://replicate.com/docs/reference/http
"""

from __future__ import annotations

import logging
from pathlib import Path

import httpx

from ..schema import AudioOutput

logger = logging.getLogger(__name__)


class ReplicateTTSClient:
    def __init__(
        self,
        *,
        api_token: str,
        version: str,
        voice_id: str,
        audio_format: str = "mp3",
    ) -> None:
        self.api_token = api_token
        self.version = version
        self.voice_id = voice_id
        self.audio_format = audio_format

    async def generate_speech(
        self,
        *,
        text: str,
        output_path: Path,
        http_client: httpx.AsyncClient,
    ) -> AudioOutput:
        logger.info(
            "Generating Replicate TTS audio",
            extra={
                "version": self.version,
                "voice_id": self.voice_id,
                "text_length": len(text),
                "audio_format": self.audio_format,
            },
        )

        # Prefer synchronous completion to keep the pipeline simple.
        resp = await http_client.post(
            "https://api.replicate.com/v1/predictions",
            headers={
                "Authorization": f"Bearer {self.api_token}",
                "Content-Type": "application/json",
                "Prefer": "wait",
            },
            json={
                "version": self.version,
                "input": {
                    "text": text,
                    "voice_id": self.voice_id,
                    "audio_format": self.audio_format,
                },
            },
        )
        if resp.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"Replicate error {resp.status_code}: {resp.text[:1200]}",
                request=resp.request,
                response=resp,
            )
        data = resp.json()

        audio_url = _extract_output_url(data)
        if not audio_url:
            raise RuntimeError(f"Replicate returned no audio output. Keys: {list(data.keys())}")

        audio_resp = await http_client.get(audio_url)
        audio_resp.raise_for_status()

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(audio_resp.content)

        file_size = len(audio_resp.content)
        estimated_duration = file_size / (128_000 / 8) if file_size > 0 else 0.0

        return AudioOutput(
            file_path=str(output_path),
            duration_seconds=round(estimated_duration, 1),
            file_size_bytes=file_size,
        )


def _extract_output_url(prediction: dict) -> str:
    """Best-effort extraction of an audio URL from Replicate prediction output."""
    out = prediction.get("output")
    if isinstance(out, str):
        return out
    if isinstance(out, list) and out and isinstance(out[0], str):
        return out[0]
    # Some models may return dicts; attempt common keys.
    if isinstance(out, dict):
        for k in ("audio", "audio_url", "url", "output"):
            v = out.get(k)
            if isinstance(v, str):
                return v
    return ""

