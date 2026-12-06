import discord
from discord import app_commands
from discord.ext import commands
import asyncio
import random
import logging
from typing import List, Optional, Tuple
from database.db import get_user, get_balance, add_balance, record_game
from utils.tictactoe_renderer import render_tictactoe_board

logger = logging.getLogger(__name__)

WINNING_COMBINATIONS = [
    # Rows
    (0, 1, 2), (3, 4, 5), (6, 7, 8),
    # Columns
    (0, 3, 6), (1, 4, 7), (2, 5, 8),
    # Diagonals
    (0, 4, 8), (2, 4, 6)
]

def check_winner(board: List[Optional[str]]) -> Tuple[Optional[str], Optional[Tuple[int, int, int]]]:
    for a, b, c in WINNING_COMBINATIONS:
        if board[a] is not None and board[a] == board[b] == board[c]:
            return board[a], (a, b, c)
    return None, None

def is_board_full(board: List[Optional[str]]) -> bool:
    return all(cell is not None for cell in board)

def analyze_board_tension(board: List[Optional[str]], active_symbol: str, active_name: str, waiting_name: str) -> Tuple[str, str, str]:
    """
    Analyzes the 3x3 board and returns:
    (tactical_badge, tactical_banner, embed_commentary)
    """
    opponent_symbol = "O" if active_symbol == "X" else "X"

    # 1. Check if opponent has 2 in a row with 1 empty (block or lose threat!)
    opponent_threat = False
    for a, b, c in WINNING_COMBINATIONS:
        line = [board[a], board[b], board[c]]
        if line.count(opponent_symbol) == 2 and line.count(None) == 1:
            opponent_threat = True
            break

    # 2. Check if active player has a winning move
    win_threat = False
    for a, b, c in WINNING_COMBINATIONS:
        line = [board[a], board[b], board[c]]
        if line.count(active_symbol) == 2 and line.count(None) == 1:
            win_threat = True
            break

    moves_played = sum(1 for cell in board if cell is not None)

    if opponent_threat:
        badge = "🚨 BLOCK OR LOSE!"
        banner = f"🚨 DANGER! {active_name.upper()} IS SWEATING BULLETS!"
        commentary = (
            f"🚨 **IMMINENT LOSS THREAT DETECTED!**\n"
            f"😰 **{active_name} is in full panic mode!** {waiting_name} has a 2-in-a-row trap lined up! "
            f"Find the block immediately or face instant defeat!"
        )
    elif win_threat:
        badge = "⚡ FINISH THEM!"
        banner = f"⚡ {active_name.upper()} HAS THE WIN IN SIGHT!"
        commentary = (
            f"⚡ **LETHAL OPPORTUNITY!**\n"
            f"🔥 **{active_name} has a winning line available!** Can they find the strike, "
            f"or will extreme pressure cause a choke?!"
        )
    elif moves_played >= 5:
        badge = "🔥 BRAIN SMOKING..."
        banner = f"🔥 {active_name.upper()} IS PARALYZED BY PRESSURE!"
        commentary = (
            f"🔥 **THE BOARD IS A MINEFIELD!**\n"
            f"🤯 **{active_name}'s brain is smoking!** Only a few safe tiles remain. "
            f"Every calculation is high stakes!"
        )
    elif moves_played >= 2:
        badge = "🤔 FINDING IT TOUGH..."
        banner = f"🤔 {active_name.upper()} IS SWEATING UNDER PRESSURE..."
        commentary = (
            f"🤔 **TACTICAL PARALYSIS!**\n"
            f"😰 **{active_name} is finding it tough!** Staring intensely at the grid, "
            f"calculating 14 parallel dimensions!"
        )
    else:
        badge = "👉 YOUR TURN"
        banner = f"⚔️ {active_name.upper()} TAKES THE OPENING MOVE..."
        commentary = (
            f"🎲 **OPENING GAMBIT!**\n"
            f"😬 **{active_name} steps onto the grid!** Tension is in the air as the first move is played."
        )

    return badge, banner, commentary

def get_best_ai_move(board: List[Optional[str]], ai_symbol: str = "O", player_symbol: str = "X") -> int:
    # 1. Winning move
    for a, b, c in WINNING_COMBINATIONS:
        line = [board[a], board[b], board[c]]
        if line.count(ai_symbol) == 2 and line.count(None) == 1:
            for idx in (a, b, c):
                if board[idx] is None:
                    return idx

    # 2. Block player's line
    for a, b, c in WINNING_COMBINATIONS:
        line = [board[a], board[b], board[c]]
        if line.count(player_symbol) == 2 and line.count(None) == 1:
            for idx in (a, b, c):
                if board[idx] is None:
                    return idx

    # 3. Take center
    if board[4] is None:
        return 4

    # 4. Take corner
    corners = [0, 2, 6, 8]
    available_corners = [c for c in corners if board[c] is None]
    if available_corners:
        return random.choice(available_corners)

    # 5. Remaining
    available = [i for i, cell in enumerate(board) if cell is None]
    return random.choice(available)


class TicTacToeTileButton(discord.ui.Button):
    def __init__(self, index: int, row: int):
        super().__init__(style=discord.ButtonStyle.secondary, label=str(index + 1), row=row)
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        view: TicTacToeGameView = self.view
        await view.handle_move(interaction, self.index)


class TicTacToeRematchButton(discord.ui.Button):
    def __init__(self):
        super().__init__(style=discord.ButtonStyle.success, label="Play Again", emoji="🔄", row=3)

    async def callback(self, interaction: discord.Interaction):
        view: TicTacToeGameView = self.view
        await view.handle_rematch(interaction)


class TicTacToeInviteView(discord.ui.View):
    def __init__(self, challenger: discord.Member, opponent: discord.Member, bet: int):
        super().__init__(timeout=60.0)
        self.challenger = challenger
        self.opponent = opponent
        self.bet = bet
        self.accepted = False

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[TicTacToeInviteView] Error during invite interaction: {error}")
        for child in self.children:
            child.disabled = True
        self.stop()
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message("⚠️ An error occurred processing this duel invitation.", ephemeral=True)
        except Exception:
            pass

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message(
                f"❌ Only {self.opponent.mention} can accept this Tic-Tac-Toe duel!",
                ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Accept Duel", style=discord.ButtonStyle.success, emoji="⚔️")
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.bet > 0:
            opp_bal = await get_balance(self.opponent.id)
            if opp_bal < self.bet:
                await interaction.response.send_message(
                    f"❌ You need at least **{self.bet:,}** chips to accept! (Balance: `{opp_bal:,}`)",
                    ephemeral=True
                )
                return

        self.accepted = True
        self.stop()
        await interaction.response.defer()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger, emoji="✖️")
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.accepted = False
        self.stop()
        await interaction.response.send_message(f"❌ {self.opponent.display_name} declined the Tic-Tac-Toe duel.", ephemeral=False)


class TicTacToeGameView(discord.ui.View):
    def __init__(
        self,
        cog: "TicTacToe",
        player_x: discord.Member | discord.User,
        player_o: Optional[discord.Member | discord.User],
        bet: int = 0
    ):
        super().__init__(timeout=120.0)
        self.cog = cog
        self.player_x = player_x
        self.player_o = player_o
        self.is_vs_bot = (player_o is None or (hasattr(player_o, "bot") and player_o.bot))
        self.bet = bet
        self.pot = bet * 2 if bet > 0 else 0

        self.board: List[Optional[str]] = [None] * 9
        self.current_turn = "X"
        self.game_over = False
        self._refunded = False
        self._payout_awarded = False
        self.lock = asyncio.Lock()
        self.message: Optional[discord.Message] = None

        # 3x3 Button Grid with numbered labels 1-9
        self.buttons: List[TicTacToeTileButton] = []
        for i in range(9):
            row = i // 3
            btn = TicTacToeTileButton(index=i, row=row)
            self.buttons.append(btn)
            self.add_item(btn)

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[TicTacToeGameView] Unhandled error during TicTacToe match: {error}")
        self.game_over = True
        for child in self.children:
            child.disabled = True
        self.stop()

        refunded = False
        if not self._refunded and not self._payout_awarded:
            self._refunded = True
            if self.bet > 0:
                try:
                    await add_balance(self.player_x.id, self.bet)
                    if not self.is_vs_bot and self.player_o:
                        await add_balance(self.player_o.id, self.bet)
                    refunded = True
                except Exception as e:
                    logger.exception(f"[TicTacToeGameView] Failed to refund match wagers: {e}")

        embed = discord.Embed(
            title="⚠️ Match Terminated",
            description=(
                "An unexpected error occurred in Tic-Tac-Toe.\n"
                + (f"All active wagers (**`{self.bet:,}`** chips each) have been refunded." if refunded else "The match has been safely closed.")
            ),
            color=discord.Color.orange()
        )
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(content=None, embed=embed, attachments=[], view=self)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except Exception:
            pass

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.game_over:
            return False

        if self.current_turn == "X" and interaction.user.id != self.player_x.id:
            await interaction.response.send_message("❌ It's not your turn!", ephemeral=True)
            return False

        if self.current_turn == "O":
            if self.is_vs_bot:
                await interaction.response.send_message("🤖 It's the bot's turn to think!", ephemeral=True)
                return False
            if self.player_o and interaction.user.id != self.player_o.id:
                await interaction.response.send_message("❌ It's not your turn!", ephemeral=True)
                return False

        return True

    def get_o_name(self) -> str:
        return "FunBot AI" if self.is_vs_bot else (self.player_o.display_name if self.player_o else "FunBot AI")

    def build_embed(
        self,
        status: str,
        winner_name: Optional[str] = None,
        new_bal: int = 0,
        tension_commentary: Optional[str] = None
    ) -> discord.Embed:
        o_name = self.get_o_name()

        if status == "playing":
            active_player = self.player_x.display_name if self.current_turn == "X" else o_name
            active_symbol = "❌" if self.current_turn == "X" else "⭕"

            embed = discord.Embed(
                title="⚔️ Tic-Tac-Toe Casino Match",
                color=discord.Color.blurple()
            )
            embed.set_image(url="attachment://tictactoe.png")

            desc = f"**❌ {self.player_x.display_name}** VS **⭕ {o_name}**\n\n"
            if self.pot > 0:
                desc += f"💰 **Total Prize Pool:** `🪙 {self.pot:,} chips` (`{self.bet:,}` each)\n"
            else:
                desc += "💰 **Stakes:** `Casual Free Play (0 chips)`\n"

            desc += f"👉 **Current Turn:** {active_symbol} **{active_player}**\n\n"
            if tension_commentary:
                desc += tension_commentary

            embed.description = desc
            embed.set_footer(text="Click any available tile (1-9) to make your move!")
            return embed

        elif status == "win":
            embed = discord.Embed(
                title=f"👑 {winner_name} WON TIC-TAC-TOE!",
                color=discord.Color.gold()
            )
            embed.set_image(url="attachment://tictactoe.png")

            if self.pot > 0:
                profit = self.pot - self.bet
                embed.description = (
                    f"**❌ {self.player_x.display_name}** VS **⭕ {o_name}**\n\n"
                    f"🏆 **Winner:** **{winner_name}**!\n"
                    f"💰 **Total Prize Pool Won:** **`+{self.pot:,}`** 🪙 chips\n"
                    f"✨ **Net Profit:** **`+{profit:,}`** chips\n"
                    f"💳 **Winner Bankroll:** `{new_bal:,}` chips"
                )
            else:
                embed.description = (
                    f"**❌ {self.player_x.display_name}** VS **⭕ {o_name}**\n\n"
                    f"🏆 **Winner:** **{winner_name}**!\n"
                    f"✨ Masterful victory in casual play!"
                )
            embed.set_footer(text="Click 'Play Again' for an instant rematch!")
            return embed

        else:  # draw
            embed = discord.Embed(
                title="🤝 TIC-TAC-TOE — CAT'S GAME (DRAW)!",
                color=discord.Color.light_grey()
            )
            embed.set_image(url="attachment://tictactoe.png")

            if self.pot > 0:
                embed.description = (
                    f"**❌ {self.player_x.display_name}** VS **⭕ {o_name}**\n\n"
                    f"🤝 **No winner this round — It's a Tie!**\n"
                    f"💰 **Stakes Refunded:** Both players received their **`{self.bet:,}`** chips back.\n"
                    f"💳 **Current Bankroll:** `{new_bal:,}` chips"
                )
            else:
                embed.description = (
                    f"**❌ {self.player_x.display_name}** VS **⭕ {o_name}**\n\n"
                    f"🤝 Both players defended brilliantly — It's a draw!"
                )
            embed.set_footer(text="Click 'Play Again' to settle the score!")
            return embed

    def update_button_visuals(self, winning_line: Optional[Tuple[int, int, int]] = None):
        """Updates button colors and emojis. Avoids disabled=True during play to maintain 100% full brightness."""
        for i, btn in enumerate(self.buttons):
            cell = self.board[i]
            if cell == "X":
                btn.emoji = "❌"
                btn.label = None
                if winning_line and i in winning_line:
                    btn.style = discord.ButtonStyle.success
                else:
                    btn.style = discord.ButtonStyle.danger
                if self.game_over:
                    btn.disabled = True
            elif cell == "O":
                btn.emoji = "⭕"
                btn.label = None
                if winning_line and i in winning_line:
                    btn.style = discord.ButtonStyle.success
                else:
                    btn.style = discord.ButtonStyle.primary
                if self.game_over:
                    btn.disabled = True
            else:
                btn.label = str(i + 1)
                btn.emoji = None
                btn.style = discord.ButtonStyle.secondary
                if self.game_over:
                    btn.disabled = True

    def get_rendered_file(
        self,
        winning_line: Optional[Tuple[int, int, int]] = None,
        winner_name: Optional[str] = None,
        is_draw: bool = False,
        tactical_badge: Optional[str] = None,
        tactical_banner: Optional[str] = None
    ) -> discord.File:
        buf = render_tictactoe_board(
            board=self.board,
            p1_name=self.player_x.display_name,
            p2_name=self.get_o_name(),
            current_turn=self.current_turn,
            bet=self.bet,
            pot=self.pot,
            winning_line=winning_line,
            winner_name=winner_name,
            is_draw=is_draw,
            tactical_badge=tactical_badge,
            tactical_banner=tactical_banner
        )
        return discord.File(buf, filename="tictactoe.png")

    async def handle_move(self, interaction: discord.Interaction, index: int):
        await interaction.response.defer()

        async with self.lock:
            if self.game_over or self.board[index] is not None:
                return

            # Apply move
            self.board[index] = self.current_turn
            winner_symbol, win_line = check_winner(self.board)

            if winner_symbol is not None:
                self.game_over = True
                self._payout_awarded = True
                self.update_button_visuals(winning_line=win_line)
                self.add_item(TicTacToeRematchButton())

                if winner_symbol == "X":
                    winner_name = self.player_x.display_name
                    winner_user = self.player_x
                    if self.bet > 0:
                        new_bal = await add_balance(self.player_x.id, self.pot)
                        await record_game(self.player_x.id, won=True)
                        if not self.is_vs_bot and self.player_o:
                            await record_game(self.player_o.id, won=False)
                    else:
                        new_bal = await get_balance(self.player_x.id)
                        await record_game(self.player_x.id, won=True)
                        if not self.is_vs_bot and self.player_o:
                            await record_game(self.player_o.id, won=False)
                else:
                    winner_name = self.get_o_name()
                    winner_user = self.player_o if not self.is_vs_bot else None
                    if self.bet > 0:
                        if not self.is_vs_bot and self.player_o:
                            new_bal = await add_balance(self.player_o.id, self.pot)
                            await record_game(self.player_o.id, won=True)
                        else:
                            new_bal = 0
                        await record_game(self.player_x.id, won=False)
                    else:
                        new_bal = await get_balance(self.player_o.id) if (not self.is_vs_bot and self.player_o) else 0
                        if not self.is_vs_bot and self.player_o:
                            await record_game(self.player_o.id, won=True)
                        await record_game(self.player_x.id, won=False)

                file = await asyncio.to_thread(self.get_rendered_file, winning_line=win_line, winner_name=winner_name)
                embed = self.build_embed("win", winner_name=winner_name, new_bal=new_bal)
                win_ping = winner_user.mention if (winner_user and not (hasattr(winner_user, 'bot') and winner_user.bot)) else winner_name
                content = f"👑 **Victory!** {win_ping} won the match! Well played! 🎉"
                await interaction.edit_original_response(content=content, embed=embed, attachments=[file], view=self)
                return

            if is_board_full(self.board):
                self.game_over = True
                self._payout_awarded = True
                self.update_button_visuals()
                self.add_item(TicTacToeRematchButton())

                new_bal = 0
                if self.bet > 0:
                    new_bal = await add_balance(self.player_x.id, self.bet)
                    if not self.is_vs_bot and self.player_o:
                        await add_balance(self.player_o.id, self.bet)
                else:
                    new_bal = await get_balance(self.player_x.id)

                file = await asyncio.to_thread(self.get_rendered_file, is_draw=True)
                embed = self.build_embed("draw", new_bal=new_bal)
                content = "🤝 **Cat's Game!** Deadlock reached — stakes have been refunded!"
                await interaction.edit_original_response(content=content, embed=embed, attachments=[file], view=self)
                return

            # Switch turn
            self.current_turn = "O" if self.current_turn == "X" else "X"
            self.update_button_visuals()

            active_name = self.player_x.display_name if self.current_turn == "X" else self.get_o_name()
            waiting_name = self.get_o_name() if self.current_turn == "X" else self.player_x.display_name
            badge, banner, commentary = analyze_board_tension(self.board, self.current_turn, active_name, waiting_name)

            file = await asyncio.to_thread(self.get_rendered_file, tactical_badge=badge, tactical_banner=banner)
            embed = self.build_embed("playing", tension_commentary=commentary)

            if self.current_turn == "X":
                content = f"👉 **It's your move, {self.player_x.mention}!** Finding it tough?! The pressure is on 😰"
            else:
                if self.is_vs_bot:
                    content = "🤖 *FunBot AI is scanning the grid with icy calculation...*"
                else:
                    content = f"👉 **It's your move, {self.player_o.mention}!** Finding it tough?! Sweating bullets 😰"

            await interaction.edit_original_response(content=content, embed=embed, attachments=[file], view=self)

        # AI Turn
        if self.is_vs_bot and self.current_turn == "O" and not self.game_over:
            await asyncio.sleep(0.7)
            async with self.lock:
                if self.game_over:
                    return

                ai_idx = get_best_ai_move(self.board, ai_symbol="O", player_symbol="X")
                self.board[ai_idx] = "O"

                winner_symbol, win_line = check_winner(self.board)
                if winner_symbol is not None:
                    self.game_over = True
                    self._payout_awarded = True
                    self.update_button_visuals(winning_line=win_line)
                    self.add_item(TicTacToeRematchButton())

                    await record_game(self.player_x.id, won=False)
                    p_bal = await get_balance(self.player_x.id)

                    file = await asyncio.to_thread(self.get_rendered_file, winning_line=win_line, winner_name="FunBot AI")
                    embed = self.build_embed("win", winner_name="FunBot AI", new_bal=p_bal)
                    content = f"🤖 **FunBot AI strikes with laser precision!** Better luck next match, {self.player_x.mention}!"
                    if self.message:
                        await self.message.edit(content=content, embed=embed, attachments=[file], view=self)
                    return

                if is_board_full(self.board):
                    self.game_over = True
                    self._payout_awarded = True
                    self.update_button_visuals()
                    self.add_item(TicTacToeRematchButton())

                    new_bal = 0
                    if self.bet > 0:
                        new_bal = await add_balance(self.player_x.id, self.bet)
                    else:
                        new_bal = await get_balance(self.player_x.id)

                    file = await asyncio.to_thread(self.get_rendered_file, is_draw=True)
                    embed = self.build_embed("draw", new_bal=new_bal)
                    content = f"🤝 **Cat's Game!** Stalemate against FunBot AI — Chips refunded!"
                    if self.message:
                        await self.message.edit(content=content, embed=embed, attachments=[file], view=self)
                    return

                self.current_turn = "X"
                self.update_button_visuals()
                badge, banner, commentary = analyze_board_tension(self.board, "X", self.player_x.display_name, "FunBot AI")
                file = await asyncio.to_thread(self.get_rendered_file, tactical_badge=badge, tactical_banner=banner)
                embed = self.build_embed("playing", tension_commentary=commentary)
                content = f"👉 **FunBot AI has moved! You're up, {self.player_x.mention}!** Sweating bullets trying to counter?! 😰"
                if self.message:
                    await self.message.edit(content=content, embed=embed, attachments=[file], view=self)

    async def handle_rematch(self, interaction: discord.Interaction):
        # Check balances
        if self.bet > 0:
            x_bal = await get_balance(self.player_x.id)
            if x_bal < self.bet:
                await interaction.response.send_message(
                    f"❌ {self.player_x.display_name} doesn't have enough chips for a rematch ({self.bet:,} needed)!",
                    ephemeral=True
                )
                return

            if not self.is_vs_bot and self.player_o:
                o_bal = await get_balance(self.player_o.id)
                if o_bal < self.bet:
                    await interaction.response.send_message(
                        f"❌ {self.player_o.display_name} doesn't have enough chips for a rematch ({self.bet:,} needed)!",
                        ephemeral=True
                    )
                    return

            # Deduct bets for rematch
            await add_balance(self.player_x.id, -self.bet)
            if not self.is_vs_bot and self.player_o:
                await add_balance(self.player_o.id, -self.bet)

        await interaction.response.defer()

        # Swap player symbols
        new_x = self.player_o if (not self.is_vs_bot and self.player_o) else self.player_x
        new_o = self.player_x if (not self.is_vs_bot and self.player_o) else None

        new_view = TicTacToeGameView(
            cog=self.cog,
            player_x=new_x,
            player_o=new_o,
            bet=self.bet
        )
        badge, banner, commentary = analyze_board_tension(new_view.board, "X", new_x.display_name, new_view.get_o_name())
        file = await asyncio.to_thread(new_view.get_rendered_file, tactical_badge=badge, tactical_banner=banner)
        embed = new_view.build_embed("playing", tension_commentary=commentary)
        content = f"🔄 **Rematch live!** 👉 First move goes to {new_x.mention}! ❌"
        msg = await interaction.followup.send(content=content, embed=embed, file=file, view=new_view)
        new_view.message = msg

    async def on_timeout(self):
        async with self.lock:
            if self.game_over:
                return
            self.game_over = True
            self._refunded = True
            for btn in self.buttons:
                btn.disabled = True

            if self.bet > 0:
                await add_balance(self.player_x.id, self.bet)
                if not self.is_vs_bot and self.player_o:
                    await add_balance(self.player_o.id, self.bet)

            if self.message:
                try:
                    embed = discord.Embed(
                        title="⏱️ Tic-Tac-Toe Timed Out",
                        description="Game abandoned due to inactivity. Chips have been refunded.",
                        color=discord.Color.dark_grey()
                    )
                    await self.message.edit(embed=embed, view=self)
                except Exception:
                    pass


class TicTacToe(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="tictactoe", description="Play Tic-Tac-Toe with HD board graphics, prize pools and chips!")
    @app_commands.describe(
        opponent="Optional player to challenge (leave empty to duel FunBot AI)",
        bet="Number of chips to wager (minimum 0, or 10+ for prize pool)"
    )
    async def tictactoe(
        self,
        interaction: discord.Interaction,
        opponent: Optional[discord.Member] = None,
        bet: int = 0
    ):
        if bet < 0:
            await interaction.response.send_message("❌ Bet cannot be negative.", ephemeral=True)
            return

        if 0 < bet < 10:
            await interaction.response.send_message("❌ Minimum wager is **10 chips** (or 0 for casual free play).", ephemeral=True)
            return

        # Check self duel
        if opponent and opponent.id == interaction.user.id:
            await interaction.response.send_message("❌ You cannot duel yourself! Leave opponent blank to challenge FunBot AI.", ephemeral=True)
            return

        # Check bot duel
        if opponent and opponent.bot:
            if opponent.id == self.bot.user.id:
                opponent = None
            else:
                await interaction.response.send_message("❌ You cannot challenge other bots. Challenge FunBot AI or a friend!", ephemeral=True)
                return

        # Check balance
        if bet > 0:
            user_bal = await get_balance(interaction.user.id)
            if user_bal < bet:
                await interaction.response.send_message(
                    f"❌ Insufficient funds! You have **{user_bal:,}** chips, but wagered **{bet:,}**.",
                    ephemeral=True
                )
                return

        # Case 1: Solo vs Bot AI
        if opponent is None:
            await interaction.response.defer()

            if bet > 0:
                await add_balance(interaction.user.id, -bet)

            game_view = TicTacToeGameView(
                cog=self,
                player_x=interaction.user,
                player_o=None,
                bet=bet
            )
            badge, banner, commentary = analyze_board_tension(game_view.board, "X", interaction.user.display_name, "FunBot AI")
            file = await asyncio.to_thread(game_view.get_rendered_file, tactical_badge=badge, tactical_banner=banner)
            embed = game_view.build_embed("playing", tension_commentary=commentary)
            content = f"⚔️ **Board is set!** 👉 First move is yours, {interaction.user.mention}! ❌"
            msg = await interaction.followup.send(content=content, embed=embed, file=file, view=game_view)
            game_view.message = msg
            return

        # Case 2: 1v1 Challenge
        if bet > 0:
            opp_bal = await get_balance(opponent.id)
            if opp_bal < bet:
                await interaction.response.send_message(
                    f"❌ {opponent.mention} does not have enough chips to match your wager! (They have `{opp_bal:,}` chips).",
                    ephemeral=True
                )
                return

        # Send invite
        invite_view = TicTacToeInviteView(challenger=interaction.user, opponent=opponent, bet=bet)
        pot = bet * 2 if bet > 0 else 0
        embed = discord.Embed(
            title="⚔️ Tic-Tac-Toe Duel Challenge",
            description=(
                f"**{interaction.user.mention}** has challenged **{opponent.mention}** to a Tic-Tac-Toe match!\n\n"
                f"💰 **Wager:** `{bet:,}` chips each\n"
                f"🏆 **Total Prize Pool:** **`{pot:,}`** 🪙 chips\n\n"
                f"{opponent.mention}, click **Accept Duel** below to launch the board!"
            ),
            color=discord.Color.gold() if bet > 0 else discord.Color.blurple()
        )
        embed.set_footer(text="Invitation expires in 60 seconds.")
        await interaction.response.send_message(content=opponent.mention, embed=embed, view=invite_view)

        await invite_view.wait()

        if not invite_view.accepted:
            return

        if bet > 0:
            await add_balance(interaction.user.id, -bet)
            await add_balance(opponent.id, -bet)

        game_view = TicTacToeGameView(
            cog=self,
            player_x=interaction.user,
            player_o=opponent,
            bet=bet
        )
        badge, banner, commentary = analyze_board_tension(game_view.board, "X", interaction.user.display_name, opponent.display_name)
        file = await asyncio.to_thread(game_view.get_rendered_file, tactical_badge=badge, tactical_banner=banner)
        embed = game_view.build_embed("playing", tension_commentary=commentary)
        orig_msg = await interaction.original_response()
        content = f"⚔️ **The duel begins!** 👉 First move goes to {interaction.user.mention}! ❌"
        await orig_msg.edit(content=content, embed=embed, attachments=[file], view=game_view)
        game_view.message = orig_msg


async def setup(bot: commands.Bot):
    await bot.add_cog(TicTacToe(bot))
