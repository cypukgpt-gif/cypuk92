from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class StoredMessage:
    platform: str  # telegram | max
    chat_id: str
    message_id: str
    event_type: str  # created | edited | removed | service
    sent_at: str  # ISO-8601
    received_at: str  # ISO-8601
    author_id: Optional[str] = None
    author_name: Optional[str] = None
    author_username: Optional[str] = None
    chat_title: Optional[str] = None
    text: Optional[str] = None
    reply_to_message_id: Optional[str] = None
    forward_from: Optional[str] = None
    media_type: Optional[str] = None
    media_paths: list[str] = field(default_factory=list)
    raw_json: dict[str, Any] = field(default_factory=dict)

    def to_row(self) -> dict[str, Any]:
        data = asdict(self)
        data["media_paths"] = json.dumps(self.media_paths, ensure_ascii=False)
        data["raw_json"] = json.dumps(self.raw_json, ensure_ascii=False)
        return data
