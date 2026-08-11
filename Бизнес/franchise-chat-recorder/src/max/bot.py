from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..config import Settings
from ..storage.db import ArchiveStore
from ..storage.models import StoredMessage, utc_now_iso
from .client import MaxApiError, MaxClient

logger = logging.getLogger(__name__)

UPDATE_TYPES = [
    "message_created",
    "message_edited",
    "message_removed",
    "bot_added",
    "bot_removed",
    "user_added",
    "user_removed",
    "chat_title_changed",
]


def _user_name(user: Optional[dict[str, Any]]) -> Optional[str]:
    if not user:
        return None
    name = user.get("name") or user.get("first_name") or ""
    last = user.get("last_name") or ""
    full = f"{name} {last}".strip()
    return full or user.get("username") or (
        str(user.get("user_id")) if user.get("user_id") is not None else None
    )


def _ms_to_iso(ts_ms: Optional[int]) -> str:
    if not ts_ms:
        return utc_now_iso()
    return datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).isoformat()


class MaxRecorder:
    def __init__(self, settings: Settings, store: ArchiveStore):
        if not settings.max_bot_token:
            raise ValueError("MAX_BOT_TOKEN is required for MAX recorder")
        self.settings = settings
        self.store = store
        self.client = MaxClient(settings.max_bot_token, settings.max_api_base)
        self.media_root = settings.media_dir / "max"
        self.media_root.mkdir(parents=True, exist_ok=True)
        self._stop = asyncio.Event()

    def _allowed(self, chat_id: Optional[int]) -> bool:
        if chat_id is None:
            return True
        allow = self.settings.max_chat_allowlist()
        return not allow or chat_id in allow

    async def handle_update(self, update: dict[str, Any]) -> None:
        update_type = update.get("update_type") or update.get("type")
        chat_id = update.get("chat_id")
        if chat_id is None and isinstance(update.get("message"), dict):
            recipient = update["message"].get("recipient") or {}
            chat_id = recipient.get("chat_id")
        if chat_id is not None and not self._allowed(int(chat_id)):
            return

        if update_type in {"message_created", "message_edited"}:
            await self._persist_message(update, update_type)
            return

        if update_type == "message_removed":
            await self._persist_removed(update)
            return

        # Service events — keep for franchise timeline
        text = self._service_text(update_type, update)
        if not text:
            logger.debug("Skip MAX update type=%s", update_type)
            return

        stored = StoredMessage(
            platform="max",
            chat_id=str(chat_id) if chat_id is not None else "unknown",
            message_id=f"evt-{update.get('timestamp')}-{update_type}",
            event_type="service",
            sent_at=_ms_to_iso(update.get("timestamp")),
            received_at=utc_now_iso(),
            author_id=str((update.get("user") or {}).get("user_id") or "") or None,
            author_name=_user_name(update.get("user")),
            author_username=(update.get("user") or {}).get("username"),
            chat_title=update.get("title") or update.get("chat_title"),
            text=text,
            raw_json=update,
        )
        await self.store.save_message(stored)

    @staticmethod
    def _service_text(update_type: Optional[str], update: dict[str, Any]) -> Optional[str]:
        mapping = {
            "bot_added": "[сервис] Бот добавлен в чат",
            "bot_removed": "[сервис] Бот удалён из чата",
            "user_added": "[сервис] Пользователь добавлен",
            "user_removed": "[сервис] Пользователь удалён/вышел",
            "chat_title_changed": f"[сервис] Новое название: {update.get('title') or update.get('chat_title')}",
        }
        return mapping.get(update_type or "")

    async def _persist_message(self, update: dict[str, Any], update_type: str) -> None:
        message = update.get("message") or {}
        body = message.get("body") or {}
        sender = message.get("sender") or update.get("user") or {}
        recipient = message.get("recipient") or {}
        chat_id = recipient.get("chat_id") or update.get("chat_id")
        message_id = body.get("mid") or body.get("seq") or message.get("body", {}).get("mid")
        if message_id is None:
            message_id = f"{chat_id}-{message.get('timestamp')}"

        text = body.get("text")
        attachments = body.get("attachments") or []
        media_type, media_paths = await self._save_attachments(
            chat_id=chat_id,
            message_id=str(message_id),
            attachments=attachments,
        )

        link = message.get("link") or {}
        reply_to = None
        forward_from = None
        if link.get("type") == "reply":
            reply_msg = link.get("message") or {}
            reply_body = reply_msg.get("body") or {}
            reply_to = reply_body.get("mid") or reply_body.get("seq")
        elif link.get("type") == "forward":
            fwd_sender = (link.get("message") or {}).get("sender") or {}
            forward_from = _user_name(fwd_sender) or "forwarded"

        event_type = "edited" if update_type == "message_edited" else "created"
        stored = StoredMessage(
            platform="max",
            chat_id=str(chat_id) if chat_id is not None else "unknown",
            message_id=str(message_id),
            event_type=event_type,
            sent_at=_ms_to_iso(message.get("timestamp") or update.get("timestamp")),
            received_at=utc_now_iso(),
            author_id=str(sender.get("user_id")) if sender.get("user_id") is not None else None,
            author_name=_user_name(sender),
            author_username=sender.get("username"),
            chat_title=recipient.get("chat_title") or update.get("chat_title"),
            text=text,
            reply_to_message_id=str(reply_to) if reply_to is not None else None,
            forward_from=forward_from,
            media_type=media_type,
            media_paths=media_paths,
            raw_json=update,
        )
        inserted = await self.store.save_message(stored)
        if inserted:
            logger.info(
                "MAX [%s] %s/%s: %s",
                event_type,
                chat_id,
                message_id,
                (text or media_type or "")[:80],
            )

    async def _persist_removed(self, update: dict[str, Any]) -> None:
        chat_id = update.get("chat_id")
        message_id = update.get("message_id") or update.get("mid") or "unknown"
        stored = StoredMessage(
            platform="max",
            chat_id=str(chat_id) if chat_id is not None else "unknown",
            message_id=str(message_id),
            event_type="removed",
            sent_at=_ms_to_iso(update.get("timestamp")),
            received_at=utc_now_iso(),
            author_id=str((update.get("user") or {}).get("user_id") or "") or None,
            author_name=_user_name(update.get("user")),
            text="[удалено]",
            raw_json=update,
        )
        await self.store.save_message(stored)

    async def _save_attachments(
        self,
        *,
        chat_id: Any,
        message_id: str,
        attachments: list[dict[str, Any]],
    ) -> tuple[Optional[str], list[str]]:
        if not attachments:
            return None, []

        chat_dir = self.media_root / str(chat_id)
        chat_dir.mkdir(parents=True, exist_ok=True)
        paths: list[str] = []
        media_type: Optional[str] = None

        for idx, att in enumerate(attachments):
            att_type = att.get("type") or "file"
            media_type = media_type or att_type
            payload = att.get("payload") or {}
            url = payload.get("url") or payload.get("fileUrl") or att.get("url")
            if not url:
                # Keep metadata even without downloadable URL
                meta_path = chat_dir / f"{message_id}_{idx}_{att_type}.json"
                meta_path.write_text(
                    __import__("json").dumps(att, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                paths.append(str(meta_path))
                continue
            ext = self._guess_ext(att_type, payload)
            target = chat_dir / f"{message_id}_{idx}{ext}"
            try:
                content = await self.client.download_file(url)
                target.write_bytes(content)
                paths.append(str(target))
            except Exception:
                logger.exception("Failed to download MAX attachment %s", url)
        return media_type, paths

    @staticmethod
    def _guess_ext(att_type: str, payload: dict[str, Any]) -> str:
        name = payload.get("filename") or payload.get("file_name") or ""
        if "." in name:
            return Path(name).suffix
        mapping = {
            "image": ".jpg",
            "photo": ".jpg",
            "video": ".mp4",
            "audio": ".mp3",
            "file": "",
            "sticker": ".png",
        }
        return mapping.get(att_type, "")

    async def start_polling(self) -> None:
        me = await self.client.get_me()
        logger.info("MAX bot started: %s", me.get("name") or me.get("username") or me)

        marker_raw = await self.store.get_state("max_marker")
        marker = int(marker_raw) if marker_raw else None

        while not self._stop.is_set():
            try:
                payload = await self.client.get_updates(
                    marker=marker,
                    limit=100,
                    timeout=30,
                    types=UPDATE_TYPES,
                )
                updates = payload.get("updates") or []
                for update in updates:
                    try:
                        await self.handle_update(update)
                    except Exception:
                        logger.exception("Failed to handle MAX update: %s", update)
                new_marker = payload.get("marker")
                if new_marker is not None:
                    marker = int(new_marker)
                    await self.store.set_state("max_marker", str(marker))
            except MaxApiError as exc:
                logger.error("MAX polling error: %s", exc)
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Unexpected MAX polling failure")
                await asyncio.sleep(5)

    async def setup_webhook(self) -> None:
        if not self.settings.max_webhook_url:
            raise ValueError("MAX_WEBHOOK_URL is required in webhook mode")
        url = self.settings.max_webhook_url.rstrip("/") + self.settings.max_webhook_path
        result = await self.client.subscribe(
            url,
            update_types=UPDATE_TYPES,
            secret=self.settings.max_webhook_secret,
        )
        logger.info("MAX webhook subscribed: %s -> %s", url, result)

    def stop(self) -> None:
        self._stop.set()

    async def close(self) -> None:
        self.stop()
        await self.client.close()
