"""Telegram webhook endpoint (keeps the bot alive on free web hosting)."""
from __future__ import annotations

import logging
from typing import Optional

from aiogram.types import Update
from fastapi import APIRouter, HTTPException, Request

from apps.bot.bot import create_bot, create_dispatcher
from ..config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/telegram", tags=["telegram"])

_bot = None
_dispatcher = None


def get_runtime():
    global _bot, _dispatcher
    if _bot is None or _dispatcher is None:
        _bot = create_bot()
        _dispatcher = create_dispatcher()
    return _bot, _dispatcher


@router.post("/webhook/{secret}")
async def telegram_webhook(secret: str, request: Request):
    if not settings.telegram_webhook_secret or secret != settings.telegram_webhook_secret:
        raise HTTPException(404, "Not found")
    payload = await request.json()
    bot, dispatcher = get_runtime()
    update = Update.model_validate(payload)
    await dispatcher.feed_webhook_update(bot, update)
    return {"ok": True}


@router.get("/status")
async def telegram_status():
    bot, _ = get_runtime()
    info = await bot.get_webhook_info()
    return {
        "webhook_url_set": bool(info.url),
        "pending_updates": info.pending_update_count,
        "last_error": info.last_error_message,
    }
