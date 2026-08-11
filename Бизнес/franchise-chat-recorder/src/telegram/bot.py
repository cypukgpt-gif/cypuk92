from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatType
from aiogram.types import Message

from ..config import Settings
from ..storage.db import ArchiveStore
from ..storage.models import StoredMessage, utc_now_iso

logger = logging.getLogger(__name__)


def _author_name(message: Message) -> Optional[str]:
    user = message.from_user
    if not user:
        return None
    parts = [user.first_name or "", user.last_name or ""]
    name = " ".join(p for p in parts if p).strip()
    return name or user.username or str(user.id)


def _detect_media(message: Message) -> tuple[Optional[str], list]:
    if message.photo:
        return "photo", [message.photo[-1]]
    if message.document:
        return "document", [message.document]
    if message.video:
        return "video", [message.video]
    if message.audio:
        return "audio", [message.audio]
    if message.voice:
        return "voice", [message.voice]
    if message.video_note:
        return "video_note", [message.video_note]
    if message.sticker:
        return "sticker", [message.sticker]
    if message.animation:
        return "animation", [message.animation]
    return None, []


def _message_text(message: Message) -> Optional[str]:
    if message.text:
        return message.text
    if message.caption:
        return message.caption
    if message.new_chat_members:
        names = ", ".join(
            (u.full_name or u.username or str(u.id)) for u in message.new_chat_members
        )
        return f"[сервис] Добавлены участники: {names}"
    if message.left_chat_member:
        u = message.left_chat_member
        return f"[сервис] Участник вышел: {u.full_name or u.username or u.id}"
    if message.new_chat_title:
        return f"[сервис] Новое название чата: {message.new_chat_title}"
    if message.pinned_message:
        return "[сервис] Закреплено сообщение"
    return None


class TelegramRecorder:
    def __init__(self, settings: Settings, store: ArchiveStore):
        if not settings.telegram_bot_token:
            raise ValueError("TELEGRAM_BOT_TOKEN is required for Telegram recorder")
        self.settings = settings
        self.store = store
        self.bot = Bot(token=settings.telegram_bot_token)
        self.dp = Dispatcher()
        self.media_root = settings.media_dir / "telegram"
        self.media_root.mkdir(parents=True, exist_ok=True)
        self._register()

    def _allowed(self, chat_id: int) -> bool:
        allow = self.settings.telegram_chat_allowlist()
        return not allow or chat_id in allow

    def _register(self) -> None:
        @self.dp.message(
            F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP, ChatType.CHANNEL})
        )
        async def on_group_message(message: Message) -> None:
            await self._persist(message, event_type="created")

        @self.dp.edited_message(
            F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP, ChatType.CHANNEL})
        )
        async def on_edited(message: Message) -> None:
            await self._persist(message, event_type="edited")

        @self.dp.channel_post()
        async def on_channel_post(message: Message) -> None:
            await self._persist(message, event_type="created")

        @self.dp.edited_channel_post()
        async def on_edited_channel_post(message: Message) -> None:
            await self._persist(message, event_type="edited")

    async def _download_media(self, message: Message) -> tuple[Optional[str], list[str]]:
        media_type, files = _detect_media(message)
        if not media_type or not files:
            return media_type, []

        chat_dir = self.media_root / str(message.chat.id)
        chat_dir.mkdir(parents=True, exist_ok=True)
        paths: list[str] = []
        for idx, file_obj in enumerate(files):
            file_id = getattr(file_obj, "file_id", None)
            if not file_id:
                continue
            ext = self._guess_ext(media_type, file_obj)
            filename = f"{message.message_id}_{idx}{ext}"
            target = chat_dir / filename
            try:
                await self.bot.download(file_obj, destination=target)
                paths.append(str(target))
            except Exception:
                logger.exception(
                    "Failed to download Telegram media %s from chat %s",
                    file_id,
                    message.chat.id,
                )
        return media_type, paths

    @staticmethod
    def _guess_ext(media_type: str, file_obj) -> str:
        name = getattr(file_obj, "file_name", None)
        if name and "." in name:
            return Path(name).suffix
        mapping = {
            "photo": ".jpg",
            "video": ".mp4",
            "audio": ".mp3",
            "voice": ".ogg",
            "video_note": ".mp4",
            "sticker": ".webp",
            "animation": ".mp4",
            "document": "",
        }
        return mapping.get(media_type, "")

    async def _persist(self, message: Message, event_type: str) -> None:
        if not self._allowed(message.chat.id):
            return

        media_type, media_paths = await self._download_media(message)
        sent_at = datetime.fromtimestamp(message.date.timestamp(), tz=timezone.utc).isoformat()
        if event_type == "edited" and message.edit_date:
            sent_at = datetime.fromtimestamp(
                message.edit_date.timestamp(), tz=timezone.utc
            ).isoformat()

        forward_from = None
        if message.forward_from:
            forward_from = message.forward_from.full_name or str(message.forward_from.id)
        elif message.forward_from_chat:
            forward_from = message.forward_from_chat.title or str(
                message.forward_from_chat.id
            )
        elif message.forward_sender_name:
            forward_from = message.forward_sender_name

        stored = StoredMessage(
            platform="telegram",
            chat_id=str(message.chat.id),
            message_id=str(message.message_id),
            event_type=event_type,
            sent_at=sent_at,
            received_at=utc_now_iso(),
            author_id=str(message.from_user.id) if message.from_user else None,
            author_name=_author_name(message),
            author_username=message.from_user.username if message.from_user else None,
            chat_title=message.chat.title,
            text=_message_text(message),
            reply_to_message_id=(
                str(message.reply_to_message.message_id)
                if message.reply_to_message
                else None
            ),
            forward_from=forward_from,
            media_type=media_type,
            media_paths=media_paths,
            raw_json=message.model_dump(mode="json"),
        )
        inserted = await self.store.save_message(stored)
        if inserted:
            logger.info(
                "TG [%s] %s/%s: %s",
                event_type,
                message.chat.id,
                message.message_id,
                (stored.text or media_type or "")[:80],
            )

    async def start(self) -> None:
        me = await self.bot.get_me()
        logger.info("Telegram bot started as @%s", me.username)
        await self.dp.start_polling(self.bot, allowed_updates=self.dp.resolve_used_update_types())

    async def stop(self) -> None:
        await self.bot.session.close()
