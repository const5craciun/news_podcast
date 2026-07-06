"""Step 4: TTS Agent.

Converts the podcast script text to speech and produces an MP3 file.
This step uses a direct REST API call via OpenRouter.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

import httpx

from ..audio.replicate_tts_client import ReplicateTTSClient
from ..audio.tts_client import TTSClient
from ..cost import record_tts_usage
from ..state import PipelineState
from . import PipelineDeps

logger = logging.getLogger(__name__)


async def run_tts(
    state: PipelineState,
    deps: PipelineDeps,
    output_dir: str = "output",
    filename_pattern: str = "news_podcast_{date}.mp3",
) -> PipelineState:
    """Execute the TTS step of the pipeline."""
    if not state.has_news or not state.podcast_script:
        logger.info("Skipping TTS step: no podcast script", extra={"run_id": state.run_id})
        return state.with_output(has_news=False)

    script = state.podcast_script
    logger.info("Running TTS step", extra={"run_id": state.run_id, "text_length": len(script.full_text)})

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    filename = filename_pattern.replace("{date}", today)
    output_path = Path(output_dir) / filename

    try:
        state = state.with_event(
            step="tts",
            kind="tts_request",
            message="Sending text to TTS",
            data={
                "provider": deps.tts_provider,
                "model_id": deps.tts_model_id,
                "voice": deps.tts_voice,
                "replicate_version": deps.replicate_version,
                "replicate_voice_id": deps.replicate_voice_id,
                "text_length": len(script.full_text),
                "output_path": str(output_path),
                "text_preview": script.full_text[:400],
            },
        )
        if deps.tts_provider.lower() == "replicate":
            if not deps.replicate_api_token:
                raise RuntimeError(
                    "REPLICATE_API_TOKEN is not set but tts.provider=replicate"
                )
            client = ReplicateTTSClient(
                api_token=deps.replicate_api_token,
                version=deps.replicate_version,
                voice_id=deps.replicate_voice_id,
                audio_format=deps.replicate_audio_format,
            )
            audio_output = await client.generate_speech(
                text=script.full_text,
                output_path=output_path,
                http_client=deps.http_client,
            )
        else:
            client = TTSClient(
                api_key=deps.openrouter_api_key,
                base_url=deps.openrouter_base_url,
                model_id=deps.tts_model_id,
                voice=deps.tts_voice,
                http_referer=deps.openrouter_http_referer,
                app_title=deps.openrouter_app_title,
            )
            audio_output = await client.generate_speech(
                text=script.full_text,
                output_path=output_path,
                http_client=deps.http_client,
            )

        if deps.pricing is not None:
            state = state.with_usage(
                record_tts_usage(
                    deps.pricing,
                    "tts",
                    (
                        f"replicate:{deps.replicate_version}"
                        if deps.tts_provider.lower() == "replicate"
                        else deps.tts_model_id
                    ),
                    len(script.full_text),
                )
            )

        logger.info(
            "Podcast audio file generated",
            extra={"run_id": state.run_id, "file_path": audio_output.file_path, "file_size_bytes": audio_output.file_size_bytes},
        )

        return state.with_output(audio_output=audio_output)

    except httpx.HTTPStatusError as e:
        body = ""
        try:
            body = e.response.text[:1200]
        except Exception:
            body = str(e)[:1200]
        state = state.with_event(
            step="tts",
            kind="error",
            message="TTS HTTP error",
            data={"status_code": e.response.status_code, "body": body},
        )
        raise RuntimeError(
            f"TTS HTTP {e.response.status_code}: {body}"
        ) from e
    except Exception as e:
        state = state.with_event(
            step="tts",
            kind="error",
            message="TTS failed",
            data={"error": str(e)},
        )
        logger.error("TTS generation failed: %s", str(e), extra={"run_id": state.run_id, "error": str(e)})
        raise
