"""
Thin client for the WhatsApp Cloud API (Meta Graph API).

Only what app/routes/whatsapp.py needs: sending a plain text reply (never a
template — see that route's module docstring on staying inside the free
24-hour customer-service window), downloading an inbound voice note for
transcription, and verifying the webhook's request signature.
"""

from __future__ import annotations

import hashlib
import hmac

import httpx
import structlog
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import settings

logger = structlog.get_logger(__name__)

GRAPH_API_BASE = "https://graph.facebook.com/v21.0"
_REQUEST_TIMEOUT_S = 15.0
_RETRYABLE_ERRORS = (httpx.TransportError,)


def verify_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Checks the `X-Hub-Signature-256` header Meta sends on every webhook
    POST, so a request can't be forged by anyone who guesses the URL."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(
        settings.WHATSAPP_APP_SECRET.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.removeprefix("sha256="))


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}"}


@retry(
    retry=retry_if_exception_type(_RETRYABLE_ERRORS),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    stop=stop_after_attempt(3),
    reraise=True,
)
async def send_text_message(to: str, body: str) -> None:
    """type=text only — never a template message, and only valid inside the
    24-hour window opened by the employer's own inbound message."""
    url = f"{GRAPH_API_BASE}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body},
    }
    async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT_S) as client:
        response = await client.post(url, json=payload, headers=_auth_headers())
    if response.is_error:
        logger.error("whatsapp.send_failed", to=to, status=response.status_code, body=response.text)
    response.raise_for_status()


@retry(
    retry=retry_if_exception_type(_RETRYABLE_ERRORS),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    stop=stop_after_attempt(3),
    reraise=True,
)
async def get_media_url(media_id: str) -> str:
    """Media IDs from an inbound message resolve to a short-lived CDN URL,
    fetched via this call (must be auth'd the same as the download itself)."""
    url = f"{GRAPH_API_BASE}/{media_id}"
    async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT_S) as client:
        response = await client.get(url, headers=_auth_headers())
    response.raise_for_status()
    return response.json()["url"]


@retry(
    retry=retry_if_exception_type(_RETRYABLE_ERRORS),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    stop=stop_after_attempt(3),
    reraise=True,
)
async def download_media(media_url: str) -> bytes:
    async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT_S) as client:
        response = await client.get(media_url, headers=_auth_headers())
    response.raise_for_status()
    return response.content
