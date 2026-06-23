#!/bin/bash
# Использование: ./scripts/transcribe_lesson.sh 0.1_погружение_p1
# Требует: ffmpeg, whisper (pip install openai-whisper)

set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NAME="${1:?Укажите имя файла без расширения, например: 0.1_погружение_p1}"
VIDEO="$ROOT/01_исходники/видео/${NAME}.mp4"
OUT="$ROOT/02_транскрипты/${NAME}"

if [[ ! -f "$VIDEO" ]]; then
  echo "Нет файла: $VIDEO"
  echo "Скачайте видео с VK и положите в 01_исходники/видео/"
  exit 1
fi

mkdir -p "$OUT"
whisper "$VIDEO" \
  --language Russian \
  --model large-v3 \
  --output_format srt,txt,json \
  --output_dir "$OUT"

echo "Готово: $OUT"
