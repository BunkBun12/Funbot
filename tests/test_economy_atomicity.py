import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock

import aiosqlite
from database.db import init_db, get_user, get_balance, set_balance, transfer
from cogs.economy import TradeConfirmView

class TestEconomyAtomicity(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Create an isolated temporary SQLite database for every test
        self.temp_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.db_path = self.temp_file.name
        self.temp_file.close()

        # Initialize fresh schema in isolated temporary database
        await init_db(db_path=self.db_path)

        # Set up test users
        self.user1 = 111111111
        self.user2 = 222222222
        self.user3 = 333333333

        await set_balance(self.user1, 1000, db_path=self.db_path)
        await set_balance(self.user2, 500, db_path=self.db_path)
        await set_balance(self.user3, 0, db_path=self.db_path)

    async def asyncTearDown(self):
        # Clean up temporary database file
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    async def test_successful_transfer(self):
        """Test a normal valid transfer updates both balances atomically."""
        success = await transfer(self.user1, self.user2, 300, db_path=self.db_path)
        self.assertTrue(success)

        bal1 = await get_balance(self.user1, db_path=self.db_path)
        bal2 = await get_balance(self.user2, db_path=self.db_path)

        self.assertEqual(bal1, 700)
        self.assertEqual(bal2, 800)

    async def test_insufficient_balance(self):
        """Test that transfer fails when sender has insufficient balance."""
        # user2 has 500 chips, tries to send 600
        success = await transfer(self.user2, self.user1, 600, db_path=self.db_path)
        self.assertFalse(success)

        # Balances must be completely untouched
        bal1 = await get_balance(self.user1, db_path=self.db_path)
        bal2 = await get_balance(self.user2, db_path=self.db_path)

        self.assertEqual(bal1, 1000)
        self.assertEqual(bal2, 500)

    async def test_zero_and_negative_amounts(self):
        """Test that non-positive transfer amounts are strictly rejected."""
        self.assertFalse(await transfer(self.user1, self.user2, 0, db_path=self.db_path))
        self.assertFalse(await transfer(self.user1, self.user2, -50, db_path=self.db_path))

        bal1 = await get_balance(self.user1, db_path=self.db_path)
        bal2 = await get_balance(self.user2, db_path=self.db_path)

        self.assertEqual(bal1, 1000)
        self.assertEqual(bal2, 500)

    async def test_self_transfer_rejected(self):
        """Test that transferring to oneself is rejected."""
        self.assertFalse(await transfer(self.user1, self.user1, 100, db_path=self.db_path))
        bal1 = await get_balance(self.user1, db_path=self.db_path)
        self.assertEqual(bal1, 1000)

    async def test_rollback_on_partial_failure(self):
        """Test that if a failure occurs mid-transaction, deduction is completely rolled back."""
        # Simulate mid-transaction failure directly on SQLite transaction
        async with aiosqlite.connect(self.db_path) as db:
            try:
                # Deduct 400 from user1
                cur = await db.execute(
                    "UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
                    (400, self.user1, 400)
                )
                self.assertEqual(cur.rowcount, 1)
                # Crash before commit
                raise RuntimeError("Simulated mid-transaction exception")
            except Exception:
                await db.rollback()

        # Sender's balance must remain 1000
        bal1 = await get_balance(self.user1, db_path=self.db_path)
        self.assertEqual(bal1, 1000)

    async def test_simultaneous_transfers_prevent_overdraft(self):
        """
        Concurrency stress test:
        Sender starts with 500 chips.
        25 concurrent transfer tasks of 200 chips each are executed simultaneously.
        Only exactly 2 transfers can succeed (2 * 200 = 400).
        The remaining 23 transfers MUST fail.
        The sender balance must NEVER drop below 0.
        """
        await set_balance(self.user1, 500, db_path=self.db_path)
        await set_balance(self.user2, 0, db_path=self.db_path)

        tasks = [
            transfer(self.user1, self.user2, 200, db_path=self.db_path)
            for _ in range(25)
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        success_count = results.count(True)
        failure_count = results.count(False)

        self.assertEqual(success_count, 2, f"Expected 2 successes, got {success_count}")
        self.assertEqual(failure_count, 23, f"Expected 23 failures, got {failure_count}")

        bal1 = await get_balance(self.user1, db_path=self.db_path)
        bal2 = await get_balance(self.user2, db_path=self.db_path)

        self.assertEqual(bal1, 100, f"Expected final sender balance 100, got {bal1}")
        self.assertEqual(bal2, 400, f"Expected final receiver balance 400, got {bal2}")
        self.assertEqual(bal1 + bal2, 500, "Total system coins must be perfectly conserved")

    async def test_simultaneous_transfers_empty_balance(self):
        """Stress test: concurrent transfers from zero balance account all fail."""
        tasks = [
            transfer(self.user3, self.user1, 50, db_path=self.db_path)
            for _ in range(20)
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        self.assertEqual(results.count(True), 0)
        self.assertEqual(results.count(False), 20)

        bal3 = await get_balance(self.user3, db_path=self.db_path)
        self.assertEqual(bal3, 0)

    async def test_trade_confirm_duplicate_click_prevention(self):
        """
        UI Layer Test:
        Simulate a user rapidly double-clicking or spamming the 'Confirm Trade' button
        on TradeConfirmView simultaneously.
        Verifies that only 1 execution is processed and duplicate confirmation clicks are dropped.
        """
        mock_sender = MagicMock()
        mock_sender.id = self.user1
        mock_sender.mention = "<@111111111>"

        mock_receiver = MagicMock()
        mock_receiver.id = self.user2
        mock_receiver.mention = "<@222222222>"

        user_lock = asyncio.Lock()
        view = TradeConfirmView(
            sender=mock_sender,
            receiver=mock_receiver,
            amount=200,
            user_lock=user_lock
        )

        call_counter = {"executed": 0}

        # Mock the internal atomic transfer to track execution count
        async def mock_atomic_transfer(sender_id, receiver_id, amount):
            call_counter["executed"] += 1
            await asyncio.sleep(0.02)  # simulate brief async I/O
            return True

        import cogs.economy
        original_transfer = cogs.economy.transfer
        cogs.economy.transfer = mock_atomic_transfer

        try:
            # Create mock interaction
            mock_interaction = MagicMock()
            mock_interaction.user.id = self.user1
            mock_interaction.response.is_done.return_value = False
            mock_interaction.response.defer = AsyncMock()
            mock_interaction.response.send_message = AsyncMock()
            mock_interaction.edit_original_response = AsyncMock()

            # Fire 10 simultaneous button clicks
            button = view.children[0]
            results = await asyncio.gather(*[
                button.callback(mock_interaction)
                for _ in range(10)
            ], return_exceptions=True)

            # Assert atomic transfer was executed EXACTLY ONCE
            self.assertEqual(call_counter["executed"], 1, "Transfer should have executed exactly once!")
            self.assertTrue(view._processed, "View must mark itself as processed.")
            self.assertTrue(button.disabled, "Button must be disabled after first click.")
        finally:
            cogs.economy.transfer = original_transfer

if __name__ == "__main__":
    unittest.main()
