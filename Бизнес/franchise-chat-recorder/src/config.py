from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Telegram
    telegram_bot_token: Optional[str] = None
    telegram_allowed_chat_ids: str = ""  # comma-separated; empty = all groups

    # MAX
    max_bot_token: Optional[str] = None
    max_api_base: str = "https://platform-api2.max.ru"
    max_allowed_chat_ids: str = ""  # comma-separated; empty = all chats
    max_mode: str = "polling"  # polling | webhook
    max_webhook_url: Optional[str] = None
    max_webhook_secret: Optional[str] = None
    max_webhook_path: str = "/webhook/max"

    # Server (for webhook mode and health)
    host: str = "0.0.0.0"
    port: int = 8080

    # Storage
    data_dir: Path = Path("./data")
    media_dir: Path = Path("./media")
    db_path: Path = Path("./data/chat_archive.sqlite3")

    # Branding / project meta for exports
    project_name: str = "Франчайзи-бук"
    timezone: str = "Europe/Moscow"

    def telegram_chat_allowlist(self) -> set[int]:
        return _parse_ids(self.telegram_allowed_chat_ids)

    def max_chat_allowlist(self) -> set[int]:
        return _parse_ids(self.max_allowed_chat_ids)


def _parse_ids(raw: str) -> set[int]:
    if not raw or not raw.strip():
        return set()
    result: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        result.add(int(part))
    return result


settings = Settings()
