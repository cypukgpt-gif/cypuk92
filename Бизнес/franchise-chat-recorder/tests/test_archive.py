from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from src.export.exporter import export_franchise_outline, export_jsonl, export_markdown
from src.storage.db import ArchiveStore
from src.storage.models import StoredMessage, utc_now_iso


class ArchiveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.sqlite3"
        self.store = ArchiveStore(self.db_path)
        await self.store.connect()

    async def asyncTearDown(self) -> None:
        await self.store.close()
        self.tmp.cleanup()

    async def test_save_and_export(self) -> None:
        msg = StoredMessage(
            platform="telegram",
            chat_id="-1001",
            message_id="10",
            event_type="created",
            sent_at=utc_now_iso(),
            received_at=utc_now_iso(),
            author_id="1",
            author_name="Иван",
            author_username="ivan",
            chat_title="Открытие франшизы",
            text="Нужно согласовать бюджет аренды помещения",
        )
        ok = await self.store.save_message(msg)
        self.assertTrue(ok)
        # duplicate should be ignored
        ok2 = await self.store.save_message(msg)
        self.assertFalse(ok2)

        rows = await self.store.iter_messages()
        self.assertEqual(len(rows), 1)

        out = Path(self.tmp.name) / "exports"
        export_jsonl(rows, out / "a.jsonl")
        export_markdown(rows, out / "a.md")
        export_franchise_outline(rows, out / "outline.md")
        self.assertTrue((out / "a.jsonl").exists())
        self.assertIn("бюджет", (out / "outline.md").read_text(encoding="utf-8").lower())

        stats = await self.store.stats()
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["by_platform"]["telegram"], 1)


if __name__ == "__main__":
    unittest.main()
