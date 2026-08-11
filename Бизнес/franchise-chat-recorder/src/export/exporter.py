from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


def _fmt_author(row: dict[str, Any]) -> str:
    name = row.get("author_name") or "Неизвестный"
    username = row.get("author_username")
    if username:
        return f"{name} (@{username})"
    return name


def _fmt_time(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M:%S %Z")
    except Exception:
        return iso


def export_jsonl(messages: list[dict[str, Any]], target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as fh:
        for row in messages:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return target


def export_markdown(
    messages: list[dict[str, Any]],
    target: Path,
    *,
    project_name: str = "Франчайзи-бук",
) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)

    by_chat: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in messages:
        key = (row["platform"], row["chat_id"])
        by_chat[key].append(row)

    lines: list[str] = [
        f"# Архив переписки — {project_name}",
        "",
        "Сырой архив групповых чатов для последующей сборки франчайзи-бук "
        "и плана открытия.",
        "",
        f"Всего сообщений: **{len(messages)}**",
        f"Чатов: **{len(by_chat)}**",
        "",
    ]

    for (platform, chat_id), rows in sorted(by_chat.items(), key=lambda x: x[0]):
        title = rows[0].get("chat_title") or chat_id
        lines.extend(
            [
                f"## {platform.upper()} — {title}",
                "",
                f"- chat_id: `{chat_id}`",
                f"- сообщений: {len(rows)}",
                "",
            ]
        )
        current_day: Optional[str] = None
        for row in rows:
            day = (row.get("sent_at") or "")[:10]
            if day and day != current_day:
                current_day = day
                lines.extend([f"### {day}", ""])

            author = _fmt_author(row)
            time = _fmt_time(row.get("sent_at") or "")
            event = row.get("event_type") or "created"
            prefix = ""
            if event == "edited":
                prefix = "✏️ "
            elif event == "removed":
                prefix = "🗑️ "
            elif event == "service":
                prefix = "🔔 "

            text = (row.get("text") or "").strip()
            media = row.get("media_type")
            media_paths = row.get("media_paths") or []
            reply = row.get("reply_to_message_id")
            forward = row.get("forward_from")

            meta_bits = [f"`{time}`", author]
            if reply:
                meta_bits.append(f"↩ reply:{reply}")
            if forward:
                meta_bits.append(f"↪ forward:{forward}")
            if media:
                meta_bits.append(f"[{media}]")

            lines.append(f"- {prefix}{' · '.join(meta_bits)}")
            if text:
                for part in text.splitlines() or [""]:
                    lines.append(f"  > {part}")
            for path in media_paths:
                lines.append(f"  > 📎 `{path}`")
            lines.append("")

    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def export_franchise_outline(
    messages: list[dict[str, Any]],
    target: Path,
) -> Path:
    """Heuristic outline seeds for franchise book from chat topics."""
    target.parent.mkdir(parents=True, exist_ok=True)

    keywords = {
        "локация": ["локац", "помещен", "аренда", "адрес", "район"],
        "бюджет": ["бюджет", "смет", "инвест", "стоимость", "цена", "руб"],
        "персонал": ["сотруд", "найм", "персонал", "зарплат", "ваканс"],
        "маркетинг": ["маркет", "реклам", "лид", "трафик", "smm", "контент"],
        "операционка": ["процесс", "регламент", "чек-лист", "операц", "стандарт"],
        "юридика": ["договор", "ооо", "ип", "лиценз", "юрист", "франшиз"],
        "открытие": ["открыт", "запуск", "старт", "план", "roadmap", "этап"],
        "обучение": ["обучен", "онборд", "тренинг", "курс", "настав"],
    }

    buckets: dict[str, list[dict[str, Any]]] = {k: [] for k in keywords}
    buckets["прочее"] = []

    for row in messages:
        text = (row.get("text") or "").lower()
        if not text or text.startswith("[сервис]") or text == "[удалено]":
            continue
        placed = False
        for topic, words in keywords.items():
            if any(w in text for w in words):
                buckets[topic].append(row)
                placed = True
                break
        if not placed:
            buckets["прочее"].append(row)

    lines = [
        "# Черновик структуры франчайзи-бук (из переписки)",
        "",
        "Автоматическая группировка по ключевым словам. "
        "Используйте как стартовый каркас, затем отредактируйте вручную.",
        "",
    ]
    for topic, rows in buckets.items():
        if not rows:
            continue
        lines.extend([f"## {topic.capitalize()}", "", f"Фрагментов: {len(rows)}", ""])
        for row in rows[:40]:
            author = row.get("author_name") or "?"
            snippet = (row.get("text") or "").replace("\n", " ")
            if len(snippet) > 220:
                snippet = snippet[:217] + "..."
            lines.append(
                f"- [{row.get('platform')}] {_fmt_time(row.get('sent_at') or '')} "
                f"**{author}**: {snippet}"
            )
        if len(rows) > 40:
            lines.append(f"- … ещё {len(rows) - 40}")
        lines.append("")

    target.write_text("\n".join(lines), encoding="utf-8")
    return target
