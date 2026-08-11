# Бот-архиватор переписки Telegram + MAX

Сохраняет **всю** переписку из групповых чатов Telegram и MAX в единую базу.
Дальше из архива можно собрать франчайзи-бук и план открытия.

## Что умеет

- Telegram: сообщения, правки, медиа, ответы, пересылки, сервисные события
- MAX: `message_created/edited/removed`, вступления/выходы, смена названия
- Единый SQLite-архив + файлы медиа на диске
- Экспорт в Markdown / JSONL + черновик структуры франчайзи-бук

## Быстрый старт

### 1. Telegram-бот

1. Создайте бота у [@BotFather](https://t.me/BotFather) → получите токен.
2. Обязательно отключите privacy mode: `/setprivacy` → **Disable**.  
   Иначе бот не увидит обычные сообщения в группе.
3. Добавьте бота в группу и сделайте администратором (рекомендуется).
4. Напишите любое сообщение в группе — оно начнёт писаться в архив после запуска.

### 2. MAX-бот

1. Создайте бота в [MAX для разработчиков](https://dev.max.ru/) / «MAX для бизнеса».
2. Скопируйте токен (Authorization).
3. Добавьте бота в группу MAX и сделайте **администратором** — без этого события группы не приходят.
4. API: `https://platform-api2.max.ru`.

### 3. Запуск локально

```bash
cd Бизнес/franchise-chat-recorder
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# заполните TELEGRAM_BOT_TOKEN и/или MAX_BOT_TOKEN
python -m src.main
```

Проверка:

```bash
curl http://127.0.0.1:8080/health
```

### 4. Docker

```bash
cp .env.example .env
# заполните токены
docker compose up -d --build
```

## Режимы MAX

| Режим | Когда использовать |
|-------|--------------------|
| `MAX_MODE=polling` | Быстрый старт, сервер без публичного HTTPS |
| `MAX_MODE=webhook` | Production: нужен HTTPS URL + `MAX_WEBHOOK_SECRET` |

Для webhook укажите:

```env
MAX_MODE=webhook
MAX_WEBHOOK_URL=https://your-domain.example
MAX_WEBHOOK_SECRET=длинный-секрет
```

Эндпоинт: `POST /webhook/max` (секрет в заголовке `X-Max-Bot-Api-Secret`).

## Экспорт для франчайзи-бук

```bash
python scripts/export_transcript.py --out ./exports
```

Получите:

- `exports/archive.jsonl` — сырой архив (удобно для AI/скриптов)
- `exports/archive.md` — читаемая хронология по чатам и дням
- `exports/franchise_outline.md` — черновик разделов (локация, бюджет, персонал…)

Фильтры:

```bash
python scripts/export_transcript.py --platform telegram --out ./exports/tg
python scripts/export_transcript.py --platform max --chat-id 123456 --out ./exports/max
```

## Структура данных

```
data/chat_archive.sqlite3   # все сообщения
media/telegram/<chat_id>/   # вложения Telegram
media/max/<chat_id>/        # вложения MAX
exports/                    # выгрузки
```

Каждая запись: платформа, чат, автор, время, текст, тип медиа, пути файлов, raw JSON.

## Ограничение чатов

Если бот состоит в нескольких группах, можно писать только нужные:

```env
TELEGRAM_ALLOWED_CHAT_IDS=-100123,-100456
MAX_ALLOWED_CHAT_IDS=111,222
```

Как узнать chat_id: напишите в группе, затем:

```bash
curl http://127.0.0.1:8080/health
```

В `stats.chats` появятся id чатов.

## Дальше: франчайзи-бук

1. Копите переписку 2–4 недели открытия/подготовки.
2. Экспортируйте `archive.md` + `franchise_outline.md`.
3. Отдайте архив в Cursor/ChatGPT с промптом:

> На основе переписки собери франчайзи-бук: этапы открытия, чек-листы, бюджет, роли, риски, FAQ. Сохрани структуру разделов и цитаты из чата как источники.

## Важно

- Бот фиксирует сообщения **с момента добавления**. Историю до вступления API обычно не отдаёт.
- Не коммитьте `.env`, `data/`, `media/` — там токены и переписка.
- В Telegram без `/setprivacy Disable` архив будет почти пустым.
