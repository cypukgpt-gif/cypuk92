#!/usr/bin/env python3
"""Export archived chat messages to JSONL / Markdown / franchise outline."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import settings
from src.export.exporter import export_franchise_outline, export_jsonl, export_markdown
from src.storage.db import ArchiveStore


async def run(args: argparse.Namespace) -> None:
    store = ArchiveStore(Path(args.db) if args.db else settings.db_path)
    await store.connect()
    try:
        messages = await store.iter_messages(platform=args.platform, chat_id=args.chat_id)
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)

        jsonl_path = export_jsonl(messages, out_dir / "archive.jsonl")
        md_path = export_markdown(
            messages,
            out_dir / "archive.md",
            project_name=settings.project_name,
        )
        outline_path = export_franchise_outline(messages, out_dir / "franchise_outline.md")

        stats = await store.stats()
        print(f"Exported {len(messages)} messages")
        print(f"  JSONL:   {jsonl_path}")
        print(f"  Markdown:{md_path}")
        print(f"  Outline: {outline_path}")
        print(f"DB stats: {stats}")
    finally:
        await store.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Export franchise chat archive")
    parser.add_argument("--db", help="Path to sqlite DB")
    parser.add_argument("--out", default="./exports", help="Output directory")
    parser.add_argument("--platform", choices=["telegram", "max"], default=None)
    parser.add_argument("--chat-id", default=None)
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
