"""Telegram private-channel document storage (optional layer).

PostgreSQL keeps the metadata; Telegram only stores the original bytes.
The platform continues to work when Telegram is unreachable or unconfigured.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

import httpx

from ..config import settings

logger = logging.getLogger(__name__)

API_BASE = "https://api.telegram.org"


def _api(method: str) -> str:
    return f"{API_BASE}/bot{settings.telegram_bot_token}/{method}"


def enabled() -> bool:
    return bool(settings.telegram_bot_token and settings.telegram_storage_channel_id)


async def upload_document(data: bytes, filename: str, caption: str = "") -> Dict[str, Any]:
    """Upload bytes to the configured private channel. Returns Telegram references."""
    if not enabled():
        raise RuntimeError("Telegram storage channel is not configured")
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(
            _api("sendDocument"),
            data={
                "chat_id": settings.telegram_storage_channel_id,
                "caption": caption[:1000],
                "disable_notification": "true",
            },
            files={"document": (filename, data, "application/pdf")},
        )
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram upload failed: {payload.get('description', 'unknown error')}")
    result = payload["result"]
    document = result.get("document", {})
    return {
        "channel_id": str(result.get("chat", {}).get("id", settings.telegram_storage_channel_id)),
        "message_id": result.get("message_id"),
        "file_id": document.get("file_id"),
        "file_unique_id": document.get("file_unique_id"),
        "file_name": document.get("file_name", filename),
        "file_size": document.get("file_size", len(data)),
    }


async def get_file_bytes(file_id: str) -> bytes:
    if not settings.telegram_bot_token:
        raise RuntimeError("Telegram bot token is not configured")
    async with httpx.AsyncClient(timeout=120) as client:
        meta = await client.get(_api("getFile"), params={"file_id": file_id})
        payload = meta.json()
        if not payload.get("ok"):
            raise RuntimeError(f"getFile failed: {payload.get('description')}")
        file_path = payload["result"]["file_path"]
        response = await client.get(
            f"{API_BASE}/file/bot{settings.telegram_bot_token}/{file_path}"
        )
        response.raise_for_status()
        return response.content


async def channel_status() -> Dict[str, Any]:
    if not enabled():
        return {"enabled": False, "ok": False, "detail": "Storage channel not configured"}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(
                _api("getChat"), params={"chat_id": settings.telegram_storage_channel_id}
            )
        payload = response.json()
        if not payload.get("ok"):
            return {"enabled": True, "ok": False, "detail": payload.get("description")}
        chat = payload["result"]
        return {
            "enabled": True,
            "ok": True,
            "title": chat.get("title"),
            "type": chat.get("type"),
            "chat_id": str(chat.get("id")),
        }
    except Exception as exc:  # network failure must never break the app
        logger.warning("telegram channel status check failed: %s", exc)
        return {"enabled": True, "ok": False, "detail": str(exc)}


def storage_reference(payload: Dict[str, Any]) -> str:
    return f"tg:{payload.get('channel_id')}:{payload.get('message_id')}:{payload.get('file_id')}"


def parse_reference(reference: Optional[str]) -> Optional[str]:
    if not reference or not reference.startswith("tg:"):
        return None
    parts = reference.split(":")
    return parts[3] if len(parts) >= 4 else None
