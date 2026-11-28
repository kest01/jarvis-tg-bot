"""Offline tests for `ResetService` using the `FakeChatCleaner` port fake."""

from __future__ import annotations

import asyncio
import unittest

from services.reset_service import RESET_BATCH_SIZE, ResetService
from tests.fakes import FakeChatCleaner


class ResetServiceTest(unittest.TestCase):
    def test_deletes_backwards_from_command_in_batches(self) -> None:
        cleaner = FakeChatCleaner()
        service = ResetService(cleaner=cleaner, scan_depth=250)

        asyncio.run(service.reset(chat_id=42, command_message_id=300))

        self.assertEqual(len(cleaner.calls), 3)
        for call in cleaner.calls:
            self.assertEqual(call["chat_id"], 42)
            self.assertLessEqual(len(call["message_ids"]), RESET_BATCH_SIZE)
        all_ids = [i for call in cleaner.calls for i in call["message_ids"]]
        self.assertEqual(all_ids, list(range(300, 50, -1)))

    def test_stops_at_message_id_one(self) -> None:
        cleaner = FakeChatCleaner()
        service = ResetService(cleaner=cleaner, scan_depth=300)

        asyncio.run(service.reset(chat_id=1, command_message_id=5))

        self.assertEqual(cleaner.calls, [{"chat_id": 1, "message_ids": [5, 4, 3, 2, 1]}])

    def test_failed_batch_is_skipped_and_remaining_batches_run(self) -> None:
        cleaner = FakeChatCleaner(fail_ids={300})
        service = ResetService(cleaner=cleaner, scan_depth=250)

        asyncio.run(service.reset(chat_id=42, command_message_id=300))

        self.assertEqual(len(cleaner.calls), 3)


if __name__ == "__main__":
    unittest.main()
