"""Rayno Learn API application entrypoint."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import init_db
from .routes import admin, analytics, auth, practice, student, telegram, tests

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("rayno")

STATIC_DIR = Path(__file__).parent / "static"
INDEX_FILE = STATIC_DIR / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.auto_ingest_enabled and settings.is_production:
        try:
            from .services import bulk_ingest

            if bulk_ingest.top_up(settings.auto_ingest_target, created_by="ingest:startup"):
                logger.info("question bank below target; dataset import started in the background")
        except Exception as exc:  # never block startup on a content refresh
            logger.warning("could not start dataset top-up: %s", exc)
    if settings.telegram_bot_token and settings.public_base_url and settings.telegram_webhook_secret:
        bot = None
        try:
            from apps.bot import bot as bot_module

            bot = bot_module.create_bot()
            await bot_module.configure_bot(bot)
        except Exception as exc:  # never block startup on Telegram issues
            logger.warning("could not configure telegram bot: %s", exc)
        finally:
            if bot is not None:
                # Close the HTTP session only: Bot.close() calls the rate-limited
                # Telegram "close" method, which floods during frequent restarts.
                try:
                    await bot.session.close()
                except Exception:
                    pass
    logger.info("%s ready (env=%s)", settings.app_name, settings.environment)
    yield


app = FastAPI(
    title=f"{settings.app_name} API",
    version="1.0.0",
    description="NEET learning platform: practice, test series, analytics, content pipeline.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(auth.admin_router)
app.include_router(student.router)
app.include_router(practice.router)
app.include_router(tests.router)
app.include_router(analytics.router)
app.include_router(admin.router)
app.include_router(telegram.router)


@app.get("/healthz", tags=["system"])
def healthz():
    return {"status": "ok", "service": settings.app_name, "environment": settings.environment}


@app.get("/api/v1/health", tags=["system"])
def api_health():
    return {
        "status": "ok",
        "version": "1.0.0",
        "telegram_bot_configured": bool(settings.telegram_bot_token),
        "ai_configured": settings.ai_provider in {"openai", "gemini"} and bool(settings.ai_api_key),
    }


def _spa(path: str) -> FileResponse:
    if INDEX_FILE.exists():
        return FileResponse(INDEX_FILE)
    return JSONResponse(
        {
            "detail": "Frontend bundle not built yet. Run `pnpm build` in /web (see README).",
            "requested_path": path,
        },
        status_code=503,
    )


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/app")


for route_prefix in ("app", "admin"):
    app.add_api_route(f"/{route_prefix}", lambda prefix=route_prefix: _spa(prefix), include_in_schema=False)
    app.add_api_route(
        f"/{route_prefix}/{{path:path}}", lambda path, prefix=route_prefix: _spa(f"{prefix}/{path}"),
        include_in_schema=False,
    )

if (STATIC_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")
if STATIC_DIR.exists():
    for extra in ("favicon.svg", "logo.jpg", "manifest.webmanifest", "robots.txt"):
        if (STATIC_DIR / extra).exists():
            app.add_api_route(
                f"/{extra}", lambda name=extra: FileResponse(STATIC_DIR / name), include_in_schema=False
            )
