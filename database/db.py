import aiosqlite
from datetime import datetime, timezone
import os
from contextlib import asynccontextmanager

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "economy.db")
STARTING_BALANCE = 1000
BUSY_TIMEOUT_MS = 5000

@asynccontextmanager
async def get_connection(db_path: str = DB_PATH):
    """
    Asynchronous context manager for SQLite database connections.
    - Sets busy_timeout to 5000ms so concurrent access waits instead of crashing with 'database is locked'.
    - Guarantees the database connection is closed properly in a `finally` block,
      even when exceptions or cancellations occur.
    """
    db = await aiosqlite.connect(db_path, timeout=BUSY_TIMEOUT_MS / 1000.0)
    try:
        await db.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS};")
        yield db
    finally:
        await db.close()

async def init_db(db_path: str = DB_PATH):
    """
    Initializes the SQLite database:
    - Enables Write-Ahead Logging (WAL) mode for high-concurrency read/write operations.
    - Configures a 5000ms busy timeout.
    - Creates the `users` table if it does not already exist, preserving all existing tables and data.
    """
    async with get_connection(db_path) as db:
        await db.execute("PRAGMA journal_mode = WAL;")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                balance INTEGER DEFAULT 1000,
                last_daily TEXT,
                wins INTEGER DEFAULT 0,
                losses INTEGER DEFAULT 0
            )
        """)
        await db.commit()

async def get_user(user_id: int, db_path: str = DB_PATH) -> dict:
    async with get_connection(db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            if row is None:
                await db.execute(
                    "INSERT INTO users (user_id, balance, wins, losses) VALUES (?, ?, 0, 0)",
                    (user_id, STARTING_BALANCE)
                )
                await db.commit()
                return {
                    "user_id": user_id,
                    "balance": STARTING_BALANCE,
                    "last_daily": None,
                    "wins": 0,
                    "losses": 0
                }
            return dict(row)

async def get_balance(user_id: int, db_path: str = DB_PATH) -> int:
    user = await get_user(user_id, db_path=db_path)
    return user["balance"]

async def add_balance(user_id: int, amount: int, db_path: str = DB_PATH) -> int:
    await get_user(user_id, db_path=db_path)  # Ensure exists
    async with get_connection(db_path) as db:
        await db.execute("UPDATE users SET balance = MAX(0, balance + ?) WHERE user_id = ?", (amount, user_id))
        await db.commit()
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0

async def set_balance(user_id: int, new_balance: int, db_path: str = DB_PATH) -> int:
    await get_user(user_id, db_path=db_path)
    new_balance = max(0, new_balance)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE users SET balance = ? WHERE user_id = ?", (new_balance, user_id))
        await db.commit()
        return new_balance

async def set_daily_claim(user_id: int, bonus_amount: int, db_path: str = DB_PATH) -> int:
    await get_user(user_id, db_path=db_path)
    now_iso = datetime.now(timezone.utc).isoformat()
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE users SET balance = MAX(0, balance + ?), last_daily = ? WHERE user_id = ?",
            (bonus_amount, now_iso, user_id)
        )
        await db.commit()
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            return row[0]

async def record_game(user_id: int, won: bool, db_path: str = DB_PATH) -> int:
    """Increments wins or losses count for user, leaving balance untouched. Returns current balance."""
    await get_user(user_id, db_path=db_path)
    stat_column = "wins" if won else "losses"
    async with get_connection(db_path) as db:
        await db.execute(
            f"UPDATE users SET {stat_column} = {stat_column} + 1 WHERE user_id = ?",
            (user_id,)
        )
        await db.commit()
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0

async def transfer(sender_id: int, receiver_id: int, amount: int, db_path: str = DB_PATH) -> bool:
    """
    Executes an atomic transfer of chips between two users.
    - Fails if amount <= 0 or sender_id == receiver_id.
    - Uses conditional SQL UPDATE (balance >= amount) to prevent race conditions and overspending.
    - Automatically rolls back if either deduction or credit affects 0 rows or encounters an error.
    """
    if not isinstance(amount, int) or amount <= 0 or sender_id == receiver_id:
        return False

    # Ensure both users exist before opening transaction
    await get_user(sender_id, db_path=db_path)
    await get_user(receiver_id, db_path=db_path)

    async with get_connection(db_path) as db:
        try:
            # 1. Atomic deduction with condition (balance >= amount)
            cur_deduct = await db.execute(
                "UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
                (amount, sender_id, amount)
            )
            if cur_deduct.rowcount == 0:
                await db.rollback()
                return False

            # 2. Credit receiver
            cur_credit = await db.execute(
                "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                (amount, receiver_id)
            )
            if cur_credit.rowcount == 0:
                await db.rollback()
                return False

            # 3. Commit entire transaction atomically
            await db.commit()
            return True
        except Exception:
            await db.rollback()
            raise

async def get_top_users(limit: int = 10, db_path: str = DB_PATH) -> list[dict]:
    async with get_connection(db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT user_id, balance, wins, losses FROM users ORDER BY balance DESC LIMIT ?",
            (limit,)
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]
