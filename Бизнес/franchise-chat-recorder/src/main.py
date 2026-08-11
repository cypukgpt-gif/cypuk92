from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from .config import settings
from .storage.db import ArchiveStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("franchise-chat-recorder")


store = ArchiveStore(settings.db_path)
telegram_recorder = None
max_recorder = None
_tasks: list[asyncio.Task] = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    global telegram_recorder, max_recorder

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    await store.connect()
    logger.info("Archive DB ready: %s", settings.db_path)

    if settings.telegram_bot_token:
        from .telegram.bot import TelegramRecorder

        telegram_recorder = TelegramRecorder(settings, store)
        _tasks.append(asyncio.create_task(telegram_recorder.start(), name="telegram"))
        logger.info("Telegram recorder enabled")
    else:
        logger.warning("TELEGRAM_BOT_TOKEN not set — Telegram disabled")

    if settings.max_bot_token:
        from .max.bot import MaxRecorder

        max_recorder = MaxRecorder(settings, store)
        if settings.max_mode == "webhook":
            await max_recorder.setup_webhook()
            logger.info("MAX recorder enabled (webhook)")
        else:
            _tasks.append(
                asyncio.create_task(max_recorder.start_polling(), name="max-polling")
            )
            logger.info("MAX recorder enabled (polling)")
    else:
        logger.warning("MAX_BOT_TOKEN not set — MAX disabled")

    if not settings.telegram_bot_token and not settings.max_bot_token:
        logger.error("No bot tokens configured. Set TELEGRAM_BOT_TOKEN and/or MAX_BOT_TOKEN")

    yield

    for task in _tasks:
        task.cancel()
    if _tasks:
        await asyncio.gather(*_tasks, return_exceptions=True)
    if telegram_recorder:
        await telegram_recorder.stop()
    if max_recorder:
        await max_recorder.close()
    await store.close()
    logger.info("Shutdown complete")


app = FastAPI(title="Franchise Chat Recorder", lifespan=lifespan)


@app.get("/health")
async def health():
    stats = await store.stats()
    return {
        "ok": True,
        "telegram": bool(settings.telegram_bot_token),
        "max": bool(settings.max_bot_token),
        "max_mode": settings.max_mode if settings.max_bot_token else None,
        "stats": stats,
    }


@app.post(settings.max_webhook_path)
async def max_webhook(
    request: Request,
    x_max_bot_api_secret: Optional[str] = Header(default=None),
):
    if max_recorder is None:
        raise HTTPException(status_code=503, detail="MAX recorder is disabled")
    if settings.max_webhook_secret and x_max_bot_api_secret != settings.max_webhook_secret:
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    payload = await request.json()
    # MAX may send a single Update or a batch wrapper
    if isinstance(payload, list):
        updates = payload
    elif isinstance(payload, dict) and "updates" in payload:
        updates = payload["updates"]
    else:
        updates = [payload]
    for update in updates:
        await max_recorder.handle_update(update)
    return JSONResponse({"ok": True})


def main() -> None:
    import uvicorn

    uvicorn.run(
        "src.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
