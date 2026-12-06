import asyncio
import os
import tempfile
import unittest
import aiosqlite
from database.db import (
    init_db,
    get_connection,
    get_user,
    get_balance,
    add_balance,
    transfer,
    BUSY_TIMEOUT_MS,
)

class TestSQLiteConcurrencyAndReliability(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Create an isolated temporary SQLite database for each test
        self.temp_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.db_path = self.temp_file.name
        self.temp_file.close()

        # Initialize fresh schema in isolated temporary database
        await init_db(db_path=self.db_path)

    async def asyncTearDown(self):
        # Clean up temporary database file
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        wal_file = f"{self.db_path}-wal"
        shm_file = f"{self.db_path}-shm"
        if os.path.exists(wal_file):
            os.remove(wal_file)
        if os.path.exists(shm_file):
            os.remove(shm_file)

    async def test_wal_mode_enabled_on_init(self):
        """Test 1: Verify SQLite WAL mode is enabled during database initialization."""
        async with get_connection(self.db_path) as db:
            async with db.execute("PRAGMA journal_mode;") as cursor:
                row = await cursor.fetchone()
                self.assertEqual(row[0].lower(), "wal", f"Expected WAL mode, got {row[0]}")

    async def test_busy_timeout_configured(self):
        """Test 2: Verify the 5000ms busy timeout is configured on connections."""
        self.assertEqual(BUSY_TIMEOUT_MS, 5000)
        async with get_connection(self.db_path) as db:
            async with db.execute("PRAGMA busy_timeout;") as cursor:
                row = await cursor.fetchone()
                self.assertEqual(row[0], 5000, f"Expected 5000ms busy timeout, got {row[0]}")

    async def test_connections_closed_on_exception(self):
        """Test 3: Verify database connection is closed properly even when an unhandled exception occurs."""
        captured_db = None
        try:
            async with get_connection(self.db_path) as db:
                captured_db = db
                # Execute a valid query
                await db.execute("SELECT 1")
                # Raise an unexpected exception
                raise RuntimeError("Simulated unhandled operational exception")
        except RuntimeError:
            pass

        self.assertIsNotNone(captured_db)
        # Verify the underlying connection was closed cleanly
        self.assertIsNone(captured_db._connection, "Database connection must be closed on exception")

    async def test_concurrent_reads_and_writes_wal(self):
        """
        Test 4: Verify concurrent reads and writes in WAL mode.
        Readers should not be blocked by an in-flight uncommitted write,
        and readers read a consistent snapshot (snapshot isolation).
        """
        await get_user(101, db_path=self.db_path)
        await add_balance(101, 500, db_path=self.db_path)  # Total 1500

        read_snapshot_value = None

        async def active_writer():
            async with get_connection(self.db_path) as db:
                await db.execute("UPDATE users SET balance = 3000 WHERE user_id = 101")
                # Hold the write lock for a moment before committing
                await asyncio.sleep(0.3)
                await db.commit()

        async def non_blocking_reader():
            nonlocal read_snapshot_value
            # Wait for writer to enter transaction
            await asyncio.sleep(0.1)
            async with get_connection(self.db_path) as db:
                async with db.execute("SELECT balance FROM users WHERE user_id = 101") as cursor:
                    row = await cursor.fetchone()
                    read_snapshot_value = row[0]

        await asyncio.gather(active_writer(), non_blocking_reader())

        # Reader must have read the pre-update snapshot without being blocked
        self.assertEqual(read_snapshot_value, 1500)

        # After writer committed, subsequent read gets 3000
        final_balance = await get_balance(101, db_path=self.db_path)
        self.assertEqual(final_balance, 3000)

    async def test_concurrent_writers_queue_with_busy_timeout(self):
        """
        Test 5: Verify that when two writers overlap, the second writer waits up to
        busy_timeout (5000ms) and successfully completes without 'database is locked'.
        """
        await get_user(201, db_path=self.db_path)  # 1000

        execution_order = []

        async def writer_one():
            async with get_connection(self.db_path) as db:
                await db.execute("UPDATE users SET balance = balance + 100 WHERE user_id = 201")
                execution_order.append("w1_started")
                await asyncio.sleep(0.25)
                await db.commit()
                execution_order.append("w1_committed")

        async def writer_two():
            # Start while writer_one holds the write lock
            await asyncio.sleep(0.08)
            async with get_connection(self.db_path) as db:
                execution_order.append("w2_attempting")
                await db.execute("UPDATE users SET balance = balance + 50 WHERE user_id = 201")
                await db.commit()
                execution_order.append("w2_committed")

        await asyncio.gather(writer_one(), writer_two())

        self.assertEqual(execution_order, ["w1_started", "w2_attempting", "w1_committed", "w2_committed"])
        final_balance = await get_balance(201, db_path=self.db_path)
        self.assertEqual(final_balance, 1150)

    async def test_high_volume_concurrent_balance_operations(self):
        """
        Test 6: Verify high concurrency across multiple user accounts simultaneously.
        No deadlocks or locked database exceptions must occur.
        """
        user_ids = [300 + i for i in range(10)]
        for uid in user_ids:
            await get_user(uid, db_path=self.db_path)

        # Perform 50 concurrent balance increments
        tasks = [
            add_balance(user_ids[i % len(user_ids)], 10, db_path=self.db_path)
            for i in range(50)
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        for res in results:
            self.assertNotIsInstance(res, Exception, f"Concurrent operation failed with exception: {res}")

        # Each of the 10 users had 5 increments of 10 (+50), starting at 1000 -> 1050
        for uid in user_ids:
            bal = await get_balance(uid, db_path=self.db_path)
            self.assertEqual(bal, 1050)

    async def test_preserves_existing_data_and_schema(self):
        """
        Test 7: Verify calling init_db repeatedly never destroys or resets existing records.
        """
        await get_user(999, db_path=self.db_path)
        await add_balance(999, 4500, db_path=self.db_path)

        bal_before = await get_balance(999, db_path=self.db_path)
        self.assertEqual(bal_before, 5500)

        # Re-initialize DB (as happens on bot restart)
        await init_db(db_path=self.db_path)

        bal_after = await get_balance(999, db_path=self.db_path)
        self.assertEqual(bal_after, 5500, "Existing user balance must be preserved across init_db calls")

if __name__ == "__main__":
    unittest.main()
