"""
Speech-to-text for WhatsApp voice notes, via Google Cloud Speech-to-Text v2.

WhatsApp voice notes arrive as OGG/Opus, mono, 16kHz — that's what
_RECOGNITION_CONFIG below assumes. Returns None (not an exception) on an
empty/blank transcript, so the caller can fall back to asking the employer
to type instead, the same "fall back to typing" principle already planned
for the in-app mic (see CLAUDE.md's roadmap).

settings.STT_MODEL defaults to "chirp_2" — confirm that model name and its
region availability against the current GCP Speech-to-Text docs before
going live; model names and regional availability change over time and
this hasn't been exercised against a real GCP project yet.
"""

from __future__ import annotations

import asyncio

import structlog
from google.cloud.speech_v2 import SpeechClient
from google.cloud.speech_v2.types import cloud_speech

from app.core.config import settings

logger = structlog.get_logger(__name__)

_client: SpeechClient | None = None


def _get_client() -> SpeechClient:
    global _client
    if _client is None:
        _client = SpeechClient()
    return _client


def _recognizer_path() -> str:
    return f"projects/{settings.GOOGLE_CLOUD_PROJECT_ID}/locations/global/recognizers/_"


def _build_config() -> cloud_speech.RecognitionConfig:
    return cloud_speech.RecognitionConfig(
        explicit_decoding_config=cloud_speech.ExplicitDecodingConfig(
            encoding=cloud_speech.ExplicitDecodingConfig.AudioEncoding.OGG_OPUS,
            sample_rate_hertz=16000,
            audio_channel_count=1,
        ),
        language_codes=[settings.STT_LANGUAGE_CODE],
        model=settings.STT_MODEL,
    )


def _recognize_sync(audio_bytes: bytes) -> str:
    request = cloud_speech.RecognizeRequest(
        recognizer=_recognizer_path(),
        config=_build_config(),
        content=audio_bytes,
    )
    response = _get_client().recognize(request=request)
    parts = [
        result.alternatives[0].transcript
        for result in response.results
        if result.alternatives
    ]
    return " ".join(parts).strip()


async def transcribe(audio_bytes: bytes) -> str | None:
    """Blocking gRPC call, run off the event loop. Returns None on an empty
    transcript (silence, noise-only, or a language the model couldn't
    place) — never raises for that case, only for a genuine API failure."""
    try:
        transcript = await asyncio.to_thread(_recognize_sync, audio_bytes)
    except Exception:
        logger.exception("stt.transcribe_failed")
        return None
    return transcript or None
