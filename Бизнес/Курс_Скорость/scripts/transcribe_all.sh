#!/bin/bash
# Пакетная транскрипция всех MP4 в 01_исходники/видео/
# Использование: ./scripts/transcribe_all.sh [model]
# model: tiny|base|small|medium|large (по умолчанию small)

set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODEL="${1:-small}"
VIDEO_DIR="$ROOT/01_исходники/видео"
OUT_BASE="$ROOT/02_транскрипты"

for video in "$VIDEO_DIR"/*.mp4; do
  base="$(basename "$video" .mp4)"
  out_dir="$OUT_BASE/$base"
  if [[ -f "$out_dir/${base}.txt" ]]; then
    echo "SKIP (exists): $base"
    continue
  fi
  echo "=== $base ==="
  mkdir -p "$out_dir"
  python3 -m whisper "$video" \
    --language Russian \
    --model "$MODEL" \
    --output_format all \
    --output_dir "$out_dir"
done

echo "Готово."
