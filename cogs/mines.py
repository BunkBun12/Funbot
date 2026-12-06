import discord
from discord import app_commands
from discord.ext import commands
import random
import logging
from database.db import get_user, get_balance, add_balance, record_game

logger = logging.getLogger(__name__)

def calculate_multiplier(mines: int, gems_uncovered: int) -> float:
    """Calculates fair-odds casino multiplier with 94% RTP (matching standard casino Mines)."""
    if gems_uncovered <= 0:
        return 1.0
    total_tiles = 9
    safe_tiles = total_tiles - mines
    prob = 1.0
    for i in range(gems_uncovered):
        prob *= (safe_tiles - i) / (total_tiles - i)
    rtp = 0.94
    raw_mult = rtp / prob
    return round(max(1.05, raw_mult), 2)

class MinesTileButton(discord.ui.Button):
    def __init__(self, index: int, row: int):
        # Bright vibrant Blurple button with glowing white square for maximum brightness
        super().__init__(style=discord.ButtonStyle.primary, emoji="⬜", row=row)
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        view: MinesView = self.view
        await view.handle_tile_click(interaction, self.index)

class MinesCashOutButton(discord.ui.Button):
    def __init__(self):
        super().__init__(style=discord.ButtonStyle.success, label="Cash Out (0.00x)", emoji="💵", row=3, disabled=True)

    async def callback(self, interaction: discord.Interaction):
        view: MinesView = self.view
        await view.handle_cashout(interaction)

class MinesPlayAgainButton(discord.ui.Button):
    def __init__(self):
        super().__init__(style=discord.ButtonStyle.primary, label="Play Again", emoji="🔄", row=3)

    async def callback(self, interaction: discord.Interaction):
        view: MinesView = self.view
        await view.handle_play_again(interaction)

class MinesView(discord.ui.View):
    def __init__(self, cog: "Mines", user_id: int, user_name: str, bet: int, mines_count: int):
        super().__init__(timeout=120.0)
        self.cog = cog
        self.user_id = user_id
        self.user_name = user_name
        self.bet = bet
        self.mines_count = mines_count
        self.total_tiles = 9
        self.safe_tiles = self.total_tiles - mines_count
        self.uncovered = set()
        self.game_over = False
        self._refunded = False
        self._payout_awarded = False
        self.message: discord.Message | None = None

        # Build 3x3 grid: True = Mine, False = Gem
        board = [True] * mines_count + [False] * self.safe_tiles
        random.shuffle(board)
        self.grid = board

        # Add 9 tile buttons in 3 rows
        self.tile_buttons: list[MinesTileButton] = []
        for i in range(9):
            row = i // 3
            btn = MinesTileButton(index=i, row=row)
            self.tile_buttons.append(btn)
            self.add_item(btn)

        # Add Cash Out button
        self.cashout_button = MinesCashOutButton()
        self.add_item(self.cashout_button)

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[MinesView] Unhandled error in Mines view for user {self.user_id}: {error}")
        self.game_over = True
        for child in self.children:
            child.disabled = True
        self.stop()

        refunded = False
        if not self._refunded and not self._payout_awarded:
            self._refunded = True
            if self.bet > 0:
                try:
                    await add_balance(self.user_id, self.bet)
                    refunded = True
                except Exception as e:
                    logger.exception(f"[MinesView] Failed to refund wager to {self.user_id}: {e}")

        embed = discord.Embed(
            title="⚠️ Minefield Terminated",
            description=(
                "An unexpected error occurred while exploring the minefield.\n"
                + (f"Your active wager of **`{self.bet:,}`** chips has been refunded to your bankroll." if refunded else "The game session has been safely closed.")
            ),
            color=discord.Color.orange()
        )
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(embed=embed, view=self)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except Exception:
            pass

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ This is not your game! Start your own with `/mines`.", ephemeral=True)
            return False
        return True

    def build_status_embed(self, status: str, mult: float, next_mult: float, winnings: int, next_winnings: int, profit: int = 0, new_bal: int = 0) -> discord.Embed:
        if status == "playing":
            embed = discord.Embed(
                title="💎 Minesweeper Casino",
                description=f"**{self.user_name}** is exploring the minefield!\nPick safe tiles or cash out before hitting a bomb.",
                color=discord.Color.blue()
            )
            embed.add_field(name="💰 Wager", value=f"`{self.bet:,}` chips", inline=True)
            embed.add_field(name="💣 Mines", value=f"`{self.mines_count}`", inline=True)
            embed.add_field(name="💎 Found", value=f"`{len(self.uncovered)} / {self.safe_tiles}`", inline=True)
            if len(self.uncovered) > 0:
                embed.add_field(name="💵 Current Winnings", value=f"**`{winnings:,}`** chips `({mult:.2f}x)`", inline=True)
                embed.add_field(name="📈 Next Tile", value=f"**`{next_winnings:,}`** chips `({next_mult:.2f}x)`", inline=True)
            else:
                embed.add_field(name="📈 First Tile", value=f"**`{next_winnings:,}`** chips `({next_mult:.2f}x)`", inline=True)
            embed.set_footer(text="Click 💵 Cash Out anytime to secure your winnings!")
            return embed

        elif status == "cashed_out":
            embed = discord.Embed(
                title=f"💎 {self.user_name} cashed out!",
                color=discord.Color.green()
            )
            embed.add_field(name="💰 Bet", value=f"`{self.bet:,}` chips", inline=True)
            embed.add_field(name="💣 Mines", value=f"`{self.mines_count}`", inline=True)
            embed.add_field(name="💎 Uncovered", value=f"`{len(self.uncovered)} / {self.safe_tiles}`", inline=True)
            embed.add_field(name="🏆 Winnings", value=f"**`{winnings:,}`** chips `({mult:.2f}x)`", inline=True)
            embed.add_field(name="📈 Next Tile", value=f"~~`{next_winnings:,}` ({next_mult:.2f}x)~~", inline=True)
            embed.add_field(name="✨ Profit", value=f"**`+{profit:,}`** chips", inline=True)
            embed.set_footer(text=f"New Bankroll: {new_bal:,} chips")
            return embed

        elif status == "jackpot":
            embed = discord.Embed(
                title=f"👑 ALL GEMS CLEARED! JACKPOT!",
                description=f"Incredible! **{self.user_name}** cleared every single gem without hitting a mine!",
                color=discord.Color.gold()
            )
            embed.add_field(name="💰 Bet", value=f"`{self.bet:,}` chips", inline=True)
            embed.add_field(name="💣 Mines", value=f"`{self.mines_count}`", inline=True)
            embed.add_field(name="🏆 Winnings", value=f"**`{winnings:,}`** chips `({mult:.2f}x)`", inline=True)
            embed.add_field(name="✨ Net Profit", value=f"**`+{profit:,}`** chips", inline=True)
            embed.set_footer(text=f"New Bankroll: {new_bal:,} chips")
            return embed

        else:  # busted
            embed = discord.Embed(
                title="💥 BOOM! You hit a mine!",
                description=f"Unlucky! **{self.user_name}** stepped on a mine and lost their wager.",
                color=discord.Color.red()
            )
            embed.add_field(name="💰 Bet Lost", value=f"`-{self.bet:,}` chips", inline=True)
            embed.add_field(name="💣 Mines", value=f"`{self.mines_count}`", inline=True)
            embed.add_field(name="💎 Found", value=f"`{len(self.uncovered)} / {self.safe_tiles}`", inline=True)
            embed.set_footer(text=f"Remaining Bankroll: {new_bal:,} chips")
            return embed

    def reveal_all_tiles(self, hit_index: int | None = None):
        for i, btn in enumerate(self.tile_buttons):
            # Keep full 100% brightness (avoid setting disabled=True which fades Discord buttons to 30% opacity)
            is_mine = self.grid[i]
            if is_mine:
                if i == hit_index:
                    btn.style = discord.ButtonStyle.danger
                    btn.emoji = "💥"
                else:
                    btn.style = discord.ButtonStyle.danger
                    btn.emoji = "💣"
            else:
                if i in self.uncovered:
                    btn.style = discord.ButtonStyle.success
                    btn.emoji = "💎"
                else:
                    btn.style = discord.ButtonStyle.primary
                    btn.emoji = "💎"

    async def handle_tile_click(self, interaction: discord.Interaction, index: int):
        if self.game_over or index in self.uncovered:
            try:
                await interaction.response.defer()
            except Exception:
                pass
            return

        is_mine = self.grid[index]

        if is_mine:
            # Player stepped on a mine!
            self.game_over = True
            self._payout_awarded = True
            self.reveal_all_tiles(hit_index=index)
            self.remove_item(self.cashout_button)
            self.add_item(MinesPlayAgainButton())

            # Record loss in database
            new_bal = await get_balance(self.user_id)
            await record_game(self.user_id, won=False)

            embed = self.build_status_embed("busted", 0.0, 0.0, 0, 0, profit=-self.bet, new_bal=new_bal)
            await interaction.response.edit_message(embed=embed, view=self)
            return

        # Player found a gem!
        self.uncovered.add(index)
        clicked_btn = self.tile_buttons[index]
        clicked_btn.style = discord.ButtonStyle.success
        clicked_btn.emoji = "💎"
        # Intentionally not setting disabled=True so Discord renders at full 100% brightness

        current_count = len(self.uncovered)
        current_mult = calculate_multiplier(self.mines_count, current_count)
        current_winnings = int(self.bet * current_mult)

        # Check if all safe gems are cleared!
        if current_count >= self.safe_tiles:
            self.game_over = True
            self._payout_awarded = True
            self.reveal_all_tiles()
            self.remove_item(self.cashout_button)
            self.add_item(MinesPlayAgainButton())

            # Award jackpot payout
            profit = current_winnings - self.bet
            new_bal = await add_balance(self.user_id, current_winnings)
            await record_game(self.user_id, won=True)

            embed = self.build_status_embed("jackpot", current_mult, 0.0, current_winnings, 0, profit=profit, new_bal=new_bal)
            await interaction.response.edit_message(embed=embed, view=self)
            return

        # Next tile prediction
        next_mult = calculate_multiplier(self.mines_count, current_count + 1)
        next_winnings = int(self.bet * next_mult)

        # Update cashout button
        self.cashout_button.disabled = False
        self.cashout_button.label = f"Cash Out ({current_mult:.2f}x • {current_winnings:,})"

        embed = self.build_status_embed("playing", current_mult, next_mult, current_winnings, next_winnings)
        await interaction.response.edit_message(embed=embed, view=self)

    async def handle_cashout(self, interaction: discord.Interaction):
        if self.game_over or len(self.uncovered) == 0:
            return

        self.game_over = True
        self._payout_awarded = True
        current_count = len(self.uncovered)
        current_mult = calculate_multiplier(self.mines_count, current_count)
        current_winnings = int(self.bet * current_mult)
        profit = current_winnings - self.bet

        next_mult = calculate_multiplier(self.mines_count, current_count + 1)
        next_winnings = int(self.bet * next_mult)

        # Award payout
        new_bal = await add_balance(self.user_id, current_winnings)
        await record_game(self.user_id, won=True)

        self.reveal_all_tiles()
        self.remove_item(self.cashout_button)
        self.add_item(MinesPlayAgainButton())

        embed = self.build_status_embed("cashed_out", current_mult, next_mult, current_winnings, next_winnings, profit=profit, new_bal=new_bal)
        await interaction.response.edit_message(embed=embed, view=self)

    async def handle_play_again(self, interaction: discord.Interaction):
        user_data = await get_user(self.user_id)
        if user_data["balance"] < self.bet:
            await interaction.response.send_message(
                f"❌ You don't have enough chips to play again with **{self.bet:,}**! (Current balance: `{user_data['balance']:,}`)",
                ephemeral=True
            )
            return

        # Deduct bet for new game
        await add_balance(self.user_id, -self.bet)

        new_view = MinesView(
            cog=self.cog,
            user_id=self.user_id,
            user_name=self.user_name,
            bet=self.bet,
            mines_count=self.mines_count
        )
        first_mult = calculate_multiplier(self.mines_count, 1)
        first_winnings = int(self.bet * first_mult)
        embed = new_view.build_status_embed("playing", 1.0, first_mult, self.bet, first_winnings)
        await interaction.response.send_message(embed=embed, view=new_view)
        new_view.message = await interaction.original_response()

    async def on_timeout(self):
        if self.game_over:
            return
        self.game_over = True
        self._payout_awarded = True
        # If user picked gems and walked away, automatically secure their winnings!
        if len(self.uncovered) > 0:
            current_count = len(self.uncovered)
            current_mult = calculate_multiplier(self.mines_count, current_count)
            current_winnings = int(self.bet * current_mult)
            profit = current_winnings - self.bet
            await add_balance(self.user_id, current_winnings)
            await record_game(self.user_id, won=True)

        self.reveal_all_tiles()
        self.remove_item(self.cashout_button)
        if self.message:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass

class Mines(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="mines", description="Play Casino Mines! Uncover safe gems and cash out before hitting a bomb.")
    @app_commands.describe(
        bet="Number of chips to wager (Min 10)",
        mines="Number of hidden mines (1 to 8, default is 2)"
    )
    async def mines(self, interaction: discord.Interaction, bet: int, mines: int = 2):
        if bet < 10:
            await interaction.response.send_message("❌ Minimum bet is **10** chips.", ephemeral=True)
            return

        if mines < 1 or mines > 8:
            await interaction.response.send_message("❌ The mine count must be between **1** and **8** (out of 9 tiles).", ephemeral=True)
            return

        user_data = await get_user(interaction.user.id)
        if user_data["balance"] < bet:
            await interaction.response.send_message(
                f"❌ Insufficient funds! You have **{user_data['balance']:,}** chips, but wagered **{bet:,}**.",
                ephemeral=True
            )
            return

        await interaction.response.defer()

        # Deduct bet upfront
        await add_balance(interaction.user.id, -bet)

        view = MinesView(
            cog=self,
            user_id=interaction.user.id,
            user_name=interaction.user.display_name,
            bet=bet,
            mines_count=mines
        )

        first_mult = calculate_multiplier(mines, 1)
        first_winnings = int(bet * first_mult)
        embed = view.build_status_embed("playing", 1.0, first_mult, bet, first_winnings)

        msg = await interaction.followup.send(embed=embed, view=view)
        view.message = msg

async def setup(bot: commands.Bot):
    await bot.add_cog(Mines(bot))
