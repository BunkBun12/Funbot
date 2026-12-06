import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock

from database.db import init_db, get_balance, set_balance, add_balance
from cogs.blackjack import BlackjackView
from cogs.mines import MinesView
from cogs.russian_roulette import RussianRouletteView
from cogs.tictactoe import TicTacToeGameView
from cogs.fun import SlotsView
from cogs.economy import TradeConfirmView

class TestViewErrorHandlingAndRefunds(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Create an isolated temporary SQLite database for tests
        self.temp_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.db_path = self.temp_file.name
        self.temp_file.close()

        await init_db(db_path=self.db_path)

        self.user1_id = 111111111
        self.user2_id = 222222222

        await set_balance(self.user1_id, 1000, db_path=self.db_path)
        await set_balance(self.user2_id, 1000, db_path=self.db_path)

    async def asyncTearDown(self):
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        wal_file = f"{self.db_path}-wal"
        shm_file = f"{self.db_path}-shm"
        if os.path.exists(wal_file):
            os.remove(wal_file)
        if os.path.exists(shm_file):
            os.remove(shm_file)

    def _create_mock_interaction(self, user_id: int):
        interaction = MagicMock()
        interaction.user.id = user_id
        interaction.user.display_name = f"User_{user_id}"
        interaction.user.display_avatar.url = "http://example.com/avatar.png"
        interaction.response.is_done.return_value = True
        interaction.edit_original_response = AsyncMock()
        interaction.response.send_message = AsyncMock()
        return interaction

    async def test_blackjack_error_refunds_active_wager_exactly_once(self):
        """Test BlackjackView refunds active wager on error and prevents duplicate refunds."""
        bet = 200
        # Deduct bet as happens when /blackjack starts
        await add_balance(self.user1_id, -bet, db_path=self.db_path)
        self.assertEqual(await get_balance(self.user1_id, db_path=self.db_path), 800)

        mock_user = MagicMock()
        mock_user.id = self.user1_id
        mock_user.display_name = "Player1"
        mock_user.display_avatar.url = "http://example.com/p1.png"

        view = BlackjackView(cog=MagicMock(), user=mock_user, bet=bet)
        view.start_new_round()

        interaction = self._create_mock_interaction(self.user1_id)
        mock_item = MagicMock()

        # Monkeypatch add_balance in cogs.blackjack to use test db_path
        import cogs.blackjack
        orig_add = cogs.blackjack.add_balance
        cogs.blackjack.add_balance = lambda uid, amt: add_balance(uid, amt, db_path=self.db_path)

        try:
            # Trigger on_error
            await view.on_error(interaction, RuntimeError("Simulated card render crash"), mock_item)

            # Wager must be refunded (800 + 200 = 1000)
            bal = await get_balance(self.user1_id, db_path=self.db_path)
            self.assertEqual(bal, 1000, f"Expected balance 1000, got {bal}")
            self.assertTrue(view.ended, "Game view must be marked as ended.")
            self.assertTrue(view.is_finished(), "View must be stopped.")
            self.assertTrue(all(item.disabled for item in view.children), "All items must be disabled.")

            # Trigger on_error a SECOND time: must NOT refund again!
            await view.on_error(interaction, RuntimeError("Secondary crash"), mock_item)
            bal_after_second = await get_balance(self.user1_id, db_path=self.db_path)
            self.assertEqual(bal_after_second, 1000, "Duplicate refund must be strictly prevented!")
        finally:
            cogs.blackjack.add_balance = orig_add

    async def test_mines_error_refunds_active_wager_exactly_once(self):
        """Test MinesView refunds active wager on error and prevents duplicate payouts/refunds."""
        bet = 150
        await add_balance(self.user1_id, -bet, db_path=self.db_path)
        self.assertEqual(await get_balance(self.user1_id, db_path=self.db_path), 850)

        view = MinesView(cog=MagicMock(), user_id=self.user1_id, user_name="MinesPlayer", bet=bet, mines_count=3)
        interaction = self._create_mock_interaction(self.user1_id)
        mock_item = MagicMock()

        import cogs.mines
        orig_add = cogs.mines.add_balance
        cogs.mines.add_balance = lambda uid, amt: add_balance(uid, amt, db_path=self.db_path)

        try:
            # Trigger on_error during active game
            await view.on_error(interaction, RuntimeError("Simulated network timeout during tile click"), mock_item)

            bal = await get_balance(self.user1_id, db_path=self.db_path)
            self.assertEqual(bal, 1000, f"Expected 1000 chips after refund, got {bal}")
            self.assertTrue(view.game_over, "Mines view must be marked game_over.")
            self.assertTrue(view.is_finished(), "View must be stopped.")

            # Second call to on_error must not refund again
            await view.on_error(interaction, RuntimeError("Repeated error"), mock_item)
            self.assertEqual(await get_balance(self.user1_id, db_path=self.db_path), 1000)
        finally:
            cogs.mines.add_balance = orig_add

    async def test_mines_no_refund_if_already_settled(self):
        """Verify that if Mines is already settled (loss or cashout), on_error does not refund."""
        bet = 100
        view = MinesView(cog=MagicMock(), user_id=self.user1_id, user_name="MinesPlayer", bet=bet, mines_count=3)
        view.game_over = True
        view._payout_awarded = True

        interaction = self._create_mock_interaction(self.user1_id)
        mock_item = MagicMock()

        import cogs.mines
        orig_add = cogs.mines.add_balance
        cogs.mines.add_balance = lambda uid, amt: add_balance(uid, amt, db_path=self.db_path)

        try:
            await view.on_error(interaction, RuntimeError("Post-game error"), mock_item)
            # Balance should stay 1000
            self.assertEqual(await get_balance(self.user1_id, db_path=self.db_path), 1000)
        finally:
            cogs.mines.add_balance = orig_add

    async def test_russian_roulette_error_refunds_both_players(self):
        """Test RussianRouletteView refunds both duelists on unrecoverable error."""
        bet = 300
        # Both players pay 300 upfront
        await add_balance(self.user1_id, -bet, db_path=self.db_path)
        await add_balance(self.user2_id, -bet, db_path=self.db_path)
        self.assertEqual(await get_balance(self.user1_id, db_path=self.db_path), 700)
        self.assertEqual(await get_balance(self.user2_id, db_path=self.db_path), 700)

        mock_p1 = MagicMock()
        mock_p1.id = self.user1_id
        mock_p1.display_name = "Player1"
        mock_p1.bot = False

        mock_p2 = MagicMock()
        mock_p2.id = self.user2_id
        mock_p2.display_name = "Player2"
        mock_p2.bot = False

        view = RussianRouletteView(cog=MagicMock(), player1=mock_p1, player2=mock_p2, bet=bet)
        interaction = self._create_mock_interaction(self.user1_id)
        mock_item = MagicMock()

        import cogs.russian_roulette
        orig_add = cogs.russian_roulette.add_balance
        cogs.russian_roulette.add_balance = lambda uid, amt: add_balance(uid, amt, db_path=self.db_path)

        try:
            await view.on_error(interaction, RuntimeError("GIF generation crashed"), mock_item)

            bal1 = await get_balance(self.user1_id, db_path=self.db_path)
            bal2 = await get_balance(self.user2_id, db_path=self.db_path)
            self.assertEqual(bal1, 1000, "Player 1 must be refunded 300 chips")
            self.assertEqual(bal2, 1000, "Player 2 must be refunded 300 chips")
            self.assertTrue(view.game_over)
            self.assertTrue(view.is_finished())

            # Repeated call
            await view.on_error(interaction, RuntimeError("Repeated error"), mock_item)
            self.assertEqual(await get_balance(self.user1_id, db_path=self.db_path), 1000)
            self.assertEqual(await get_balance(self.user2_id, db_path=self.db_path), 1000)
        finally:
            cogs.russian_roulette.add_balance = orig_add

    async def test_tictactoe_error_refunds_both_players(self):
        """Test TicTacToeGameView refunds both duelists on error."""
        bet = 250
        await add_balance(self.user1_id, -bet, db_path=self.db_path)
        await add_balance(self.user2_id, -bet, db_path=self.db_path)

        mock_x = MagicMock()
        mock_x.id = self.user1_id
        mock_x.display_name = "PlayerX"
        mock_x.bot = False

        mock_o = MagicMock()
        mock_o.id = self.user2_id
        mock_o.display_name = "PlayerO"
        mock_o.bot = False

        view = TicTacToeGameView(cog=MagicMock(), player_x=mock_x, player_o=mock_o, bet=bet)
        interaction = self._create_mock_interaction(self.user1_id)
        mock_item = MagicMock()

        import cogs.tictactoe
        orig_add = cogs.tictactoe.add_balance
        cogs.tictactoe.add_balance = lambda uid, amt: add_balance(uid, amt, db_path=self.db_path)

        try:
            await view.on_error(interaction, RuntimeError("Board renderer memory error"), mock_item)

            bal1 = await get_balance(self.user1_id, db_path=self.db_path)
            bal2 = await get_balance(self.user2_id, db_path=self.db_path)
            self.assertEqual(bal1, 1000)
            self.assertEqual(bal2, 1000)
            self.assertTrue(view.game_over)
            self.assertTrue(view.is_finished())
        finally:
            cogs.tictactoe.add_balance = orig_add

    async def test_slots_error_refunds_mid_spin_wager(self):
        """Test SlotsView refunds active wager if crash occurs mid-spin."""
        bet = 100
        mock_user = MagicMock()
        mock_user.id = self.user1_id
        mock_user.display_name = "SlotsUser"

        view = SlotsView(cog=MagicMock(), user=mock_user, bet=bet)
        view._spin_active = True
        await add_balance(self.user1_id, -bet, db_path=self.db_path)
        self.assertEqual(await get_balance(self.user1_id, db_path=self.db_path), 900)

        interaction = self._create_mock_interaction(self.user1_id)
        mock_item = MagicMock()

        import cogs.fun
        orig_add = cogs.fun.add_balance
        cogs.fun.add_balance = lambda uid, amt: add_balance(uid, amt, db_path=self.db_path)

        try:
            await view.on_error(interaction, RuntimeError("Pillow slot rendering crashed"), mock_item)

            bal = await get_balance(self.user1_id, db_path=self.db_path)
            self.assertEqual(bal, 1000, "Mid-spin wager must be refunded on error")
            self.assertFalse(view._spin_active)
            self.assertTrue(view.is_finished())
        finally:
            cogs.fun.add_balance = orig_add

    async def test_trade_confirm_error_safely_cancels(self):
        """Test TradeConfirmView handles error by safely cancelling trade and disabling buttons."""
        mock_sender = MagicMock()
        mock_sender.id = self.user1_id
        mock_sender.mention = "<@111111111>"

        mock_receiver = MagicMock()
        mock_receiver.id = self.user2_id
        mock_receiver.mention = "<@222222222>"

        view = TradeConfirmView(sender=mock_sender, receiver=mock_receiver, amount=500, user_lock=asyncio.Lock())
        interaction = self._create_mock_interaction(self.user1_id)
        mock_item = MagicMock()

        await view.on_error(interaction, RuntimeError("Unexpected error in trade modal"), mock_item)
        self.assertTrue(view._processed)
        self.assertTrue(view.is_finished())
        self.assertTrue(all(item.disabled for item in view.children))

if __name__ == "__main__":
    unittest.main()
