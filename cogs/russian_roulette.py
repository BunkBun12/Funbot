import discord
from discord import app_commands
from discord.ext import commands
import asyncio
import random
import logging
from typing import Optional
from database.db import get_user, get_balance, add_balance, record_game
from utils.roulette_renderer import render_roulette_gif

logger = logging.getLogger(__name__)


def get_tension_info(chambers_left: int):
    """
    Returns (meter_bar, tension_title, commentary)
    """
    safe_chambers = max(1, chambers_left)
    bars_filled = int(round((7 - safe_chambers) / 6.0 * 10))
    bar = "▓" * bars_filled + "░" * (10 - bars_filled)
    pct = (1.0 / safe_chambers) * 100.0

    if safe_chambers == 1:
        return (f"[`{bar}`] **100% FATALITY**", "💀 CERTAIN DOOM — NO ESCAPE!", "Palms drenched, brain short-circuiting! Only one chamber left and the live round is loaded inside!")
    elif safe_chambers == 2:
        return (f"[`{bar}`] **50.0% FATALITY**", "🔥 50/50 COIN FLIP — MAXIMUM SWEAT!", "Heart rate hitting 190 BPM! Trembling fingers barely gripping the cold steel. A literal 50/50 coin flip!")
    elif safe_chambers == 3:
        return (f"[`{bar}`] **33.3% FATALITY**", "🚨 1 IN 3 — SWEATING BULLETS!", "Visible beads of sweat dripping onto the table! Every click so far has only tightened the noose!")
    elif safe_chambers == 4:
        return (f"[`{bar}`] **25.0% FATALITY**", "😨 1 IN 4 — PRESSURE ESCALATING!", "Breathing shallow and unsteady. Finding it tough to look down the barrel as the odds worsen!")
    elif safe_chambers == 5:
        return (f"[`{bar}`] **20.0% FATALITY**", "😬 1 IN 5 — NERVOUS TENSION!", "Nervous gulp... the cylinder is whittling down, and luck is wearing thin.")
    else:
        return (f"[`{bar}`] **16.7% FATALITY**", "😰 1 IN 6 — FIRST STANDOFF!", "Staring down the cylinder, hands shaking slightly as the finger reaches for the trigger...")


class RouletteInviteView(discord.ui.View):
    def __init__(self, challenger: discord.Member, opponent: discord.Member, bet: int):
        super().__init__(timeout=60.0)
        self.challenger = challenger
        self.opponent = opponent
        self.bet = bet
        self.accepted = False

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[RouletteInviteView] Error during invite interaction: {error}")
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
                f"❌ Only {self.opponent.mention} can accept this Russian Roulette duel!",
                ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Accept Standoff", style=discord.ButtonStyle.danger, emoji="🔫")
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

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.secondary, emoji="✖️")
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.accepted = False
        self.stop()
        await interaction.response.send_message(f"❌ {self.opponent.display_name} walked away from the duel.", ephemeral=False)


class RouletteRematchButton(discord.ui.Button):
    def __init__(self):
        super().__init__(style=discord.ButtonStyle.primary, label="Play Again", emoji="🔄", row=0)

    async def callback(self, interaction: discord.Interaction):
        view: RussianRouletteView = self.view
        await view.handle_rematch(interaction)


class RussianRouletteView(discord.ui.View):
    def __init__(
        self,
        cog: "RussianRoulette",
        player1: discord.Member | discord.User,
        player2: Optional[discord.Member | discord.User],
        bet: int = 0
    ):
        super().__init__(timeout=120.0)
        self.cog = cog
        self.player1 = player1
        self.player2 = player2
        self.is_vs_bot = (player2 is None or (hasattr(player2, "bot") and player2.bot))
        self.bet = bet
        self.pot = bet * 2 if bet > 0 else 0

        # Gun Setup: 6 chambers, 1 random bullet
        self.chambers_left = 6
        self.bullet_chamber = random.randint(0, 5)
        self.current_chamber = 0
        self.round_num = 1

        # Turn: 1 = player1, 2 = player2
        self.active_player_idx = 1
        self.game_over = False
        self._refunded = False
        self._payout_awarded = False
        self.lock = asyncio.Lock()
        self.message: Optional[discord.Message] = None

        # Add Trigger Button
        self.trigger_btn = discord.ui.Button(
            style=discord.ButtonStyle.danger,
            label="Pull Trigger (1 in 6)",
            emoji="🔫",
            row=0
        )
        self.trigger_btn.callback = self.on_pull_trigger
        self.add_item(self.trigger_btn)

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[RussianRouletteView] Unhandled error during duel interaction: {error}")
        self.game_over = True
        for child in self.children:
            child.disabled = True
        self.stop()

        refunded = False
        if not self._refunded and not self._payout_awarded:
            self._refunded = True
            if self.bet > 0:
                try:
                    await add_balance(self.player1.id, self.bet)
                    if not self.is_vs_bot and self.player2:
                        await add_balance(self.player2.id, self.bet)
                    refunded = True
                except Exception as e:
                    logger.exception(f"[RussianRouletteView] Failed to refund wagers: {e}")

        embed = discord.Embed(
            title="⚠️ Standoff Terminated",
            description=(
                "An unexpected error occurred during Russian Roulette.\n"
                + (f"All active wagers (**`{self.bet:,}`** chips each) have been refunded." if refunded else "The standoff has been safely aborted.")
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

    def get_p2_name(self) -> str:
        return "FunBot AI" if self.is_vs_bot else (self.player2.display_name if self.player2 else "FunBot AI")

    def get_active_player(self):
        return self.player1 if self.active_player_idx == 1 else (self.player2 if not self.is_vs_bot else None)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.game_over:
            return False

        active_player = self.get_active_player()
        if active_player and interaction.user.id != active_player.id:
            await interaction.response.send_message("❌ It's not your turn to hold the revolver!", ephemeral=True)
            return False

        return True

    def build_embed(
        self,
        status: str,
        active_name: str,
        next_name: Optional[str] = None,
        winner_name: Optional[str] = None,
        new_bal: int = 0
    ) -> discord.Embed:
        p2_name = self.get_p2_name()
        bar_str, danger_title, commentary = get_tension_info(self.chambers_left)

        if status == "playing":
            embed = discord.Embed(
                title="💀 Russian Roulette — Standoff in Progress",
                description=(
                    f"**{self.player1.display_name}** VS **{p2_name}**\n\n"
                    f"👉 **Revolver in Hand:** **{active_name}**\n"
                    f"🎯 **Odds of Firing:** **1 in {self.chambers_left}**"
                ),
                color=discord.Color.dark_red()
            )
            embed.set_image(url="attachment://roulette.gif")
            if self.pot > 0:
                embed.add_field(name="💰 Prize Pool", value=f"🪙 **`{self.pot:,}`** chips (`{self.bet:,}` each)", inline=True)
            else:
                embed.add_field(name="💰 Stakes", value="Casual Standoff (0 chips)", inline=True)
            embed.add_field(name="🔄 Round", value=f"Chamber `{7 - self.chambers_left} / 6`", inline=True)
            embed.add_field(
                name="📊 Danger Tension Meter",
                value=f"{bar_str}\n**{danger_title}**\n*{active_name} is finding it tough... {commentary}*",
                inline=False
            )
            embed.set_footer(text="Click 'Pull Trigger' when you dare!")
            return embed

        elif status == "click":
            target = next_name or (self.get_active_player().display_name if self.get_active_player() else p2_name)
            embed = discord.Embed(
                title=f"💨 *CLICK!* — {active_name} Survived!",
                description=(
                    f"**{active_name}** pulled the trigger... metallic click! The chamber was **EMPTY**!\n\n"
                    f"⚠️ **Revolver passed to:** **{target}**\n"
                    f"🎯 **New Danger Odds:** **1 in {self.chambers_left}**!"
                ),
                color=discord.Color.green()
            )
            embed.set_image(url="attachment://roulette.gif")
            if self.pot > 0:
                embed.add_field(name="💰 Prize Pool", value=f"🪙 **`{self.pot:,}`** chips", inline=True)
            embed.add_field(name="🔄 Next Round", value=f"Chamber `{7 - self.chambers_left} / 6`", inline=True)
            embed.add_field(
                name="📊 Danger Tension Meter (Rising!)",
                value=f"{bar_str}\n**{danger_title}**\n*{target} is sweating bullets... {commentary}*",
                inline=False
            )
            embed.set_footer(text="The cylinder has advanced... tension is at breaking point!")
            return embed

        else:  # "bang"
            embed = discord.Embed(
                title=f"💥 *BANG!* — Live Round Fired!",
                description=(
                    f"**{active_name}** pulled the trigger... and the live cartridge **EXPLODED**!\n\n"
                    f"💀 **{active_name} was eliminated!**\n"
                    f"🏆 **Winner & Survivor:** **{winner_name}**!"
                ),
                color=discord.Color.gold()
            )
            embed.set_image(url="attachment://roulette.gif")

            if self.pot > 0:
                profit = self.pot - self.bet
                embed.add_field(name="💰 Prize Pool Won", value=f"**`+{self.pot:,}`** 🪙 chips", inline=True)
                embed.add_field(name="✨ Net Profit", value=f"**`+{profit:,}`** chips", inline=True)
                embed.add_field(name="💳 Winner Bankroll", value=f"`{new_bal:,}` chips", inline=True)

            embed.set_footer(text="Survival of the bravest! Click 'Play Again' to reload.")
            return embed

    async def on_pull_trigger(self, interaction: discord.Interaction):
        await interaction.response.defer()

        async with self.lock:
            if self.game_over:
                return

            active_name = self.player1.display_name if self.active_player_idx == 1 else self.get_p2_name()

            # Check if bullet fired
            if self.current_chamber == self.bullet_chamber:
                # BOOM! Active player eliminated
                self.game_over = True
                self._payout_awarded = True
                self.clear_items()
                self.add_item(RouletteRematchButton())

                # Winner is the other player
                if self.active_player_idx == 1:
                    winner_name = self.get_p2_name()
                    winner_user = self.player2
                    loser_user = self.player1
                else:
                    winner_name = self.player1.display_name
                    winner_user = self.player1
                    loser_user = self.player2

                new_bal = 0
                if self.bet > 0:
                    if winner_user and not (hasattr(winner_user, "bot") and winner_user.bot):
                        new_bal = await add_balance(winner_user.id, self.pot)
                        await record_game(winner_user.id, won=True)
                    if loser_user and not (hasattr(loser_user, "bot") and loser_user.bot):
                        await record_game(loser_user.id, won=False)
                else:
                    if winner_user and not (hasattr(winner_user, "bot") and winner_user.bot):
                        new_bal = await get_balance(winner_user.id)
                        await record_game(winner_user.id, won=True)
                    if loser_user and not (hasattr(loser_user, "bot") and loser_user.bot):
                        await record_game(loser_user.id, won=False)

                buf = await asyncio.to_thread(
                    render_roulette_gif,
                    status="bang",
                    player_name=active_name,
                    next_player_name=winner_name,
                    pot=self.pot,
                    round_num=self.round_num,
                    chambers_left=self.chambers_left
                )
                file = discord.File(buf, filename="roulette.gif")
                embed = self.build_embed("bang", active_name=active_name, winner_name=winner_name, new_bal=new_bal)
                win_ping = winner_user.mention if (winner_user and not (hasattr(winner_user, 'bot') and winner_user.bot)) else winner_name
                content = f"💥 **BANG!** Live cartridge fired! {active_name} was eliminated! 🏆 Congratulations to {win_ping} for surviving!"
                await interaction.edit_original_response(content=content, embed=embed, attachments=[file], view=self)
                return

            # CLICK! Chamber was empty
            self.current_chamber += 1
            self.chambers_left -= 1
            self.round_num += 1

            # Switch turn
            self.active_player_idx = 2 if self.active_player_idx == 1 else 1

            # Update trigger button label
            self.trigger_btn.label = f"Pull Trigger (1 in {self.chambers_left})"

            next_player_obj = self.get_active_player()
            next_name = next_player_obj.display_name if next_player_obj else self.get_p2_name()

            buf = await asyncio.to_thread(
                render_roulette_gif,
                status="click",
                player_name=active_name,
                next_player_name=next_name,
                pot=self.pot,
                round_num=self.round_num,
                chambers_left=self.chambers_left
            )
            file = discord.File(buf, filename="roulette.gif")
            embed = self.build_embed("click", active_name=active_name, next_name=next_name)

            if next_player_obj:
                content = f"👉 **{active_name} survived! The revolver is in your trembling hands, {next_player_obj.mention}!** Sweating bullets (1 in {self.chambers_left}) 😰"
            else:
                content = f"🤖 *{active_name} survived! FunBot AI takes the revolver with cold mechanical deliberation... (1 in {self.chambers_left})*"

            await interaction.edit_original_response(content=content, embed=embed, attachments=[file], view=self)

        # AI Turn Handling (if playing vs FunBot AI)
        if self.is_vs_bot and self.active_player_idx == 2 and not self.game_over:
            await asyncio.sleep(1.8)
            async with self.lock:
                if self.game_over:
                    return

                ai_name = "FunBot AI"
                if self.current_chamber == self.bullet_chamber:
                    # AI got shot! Player 1 wins
                    self.game_over = True
                    self._payout_awarded = True
                    self.clear_items()
                    self.add_item(RouletteRematchButton())

                    winner_name = self.player1.display_name
                    new_bal = 0
                    if self.bet > 0:
                        new_bal = await add_balance(self.player1.id, self.pot)
                    else:
                        new_bal = await get_balance(self.player1.id)
                    await record_game(self.player1.id, won=True)

                    buf = await asyncio.to_thread(
                        render_roulette_gif,
                        status="bang",
                        player_name=ai_name,
                        next_player_name=winner_name,
                        pot=self.pot,
                        round_num=self.round_num,
                        chambers_left=self.chambers_left
                    )
                    file = discord.File(buf, filename="roulette.gif")
                    embed = self.build_embed("bang", active_name=ai_name, winner_name=winner_name, new_bal=new_bal)
                    content = f"💥 **BANG!** FunBot AI fired the live cartridge! 🏆 Congratulations {self.player1.mention}, you survived and won!"
                    if self.message:
                        await self.message.edit(content=content, embed=embed, attachments=[file], view=self)
                    return

                # AI Clicked empty!
                self.current_chamber += 1
                self.chambers_left -= 1
                self.round_num += 1
                self.active_player_idx = 1
                self.trigger_btn.label = f"Pull Trigger (1 in {self.chambers_left})"

                buf = await asyncio.to_thread(
                    render_roulette_gif,
                    status="click",
                    player_name=ai_name,
                    next_player_name=self.player1.display_name,
                    pot=self.pot,
                    round_num=self.round_num,
                    chambers_left=self.chambers_left
                )
                file = discord.File(buf, filename="roulette.gif")
                embed = self.build_embed("click", active_name=ai_name, next_name=self.player1.display_name)
                content = f"👉 **FunBot survived! The revolver is passed back to {self.player1.mention}!** Sweat dripping... odds are 1 in {self.chambers_left}! 😰"
                if self.message:
                    await self.message.edit(content=content, embed=embed, attachments=[file], view=self)

    async def handle_rematch(self, interaction: discord.Interaction):
        # Check balances
        if self.bet > 0:
            p1_bal = await get_balance(self.player1.id)
            if p1_bal < self.bet:
                await interaction.response.send_message(
                    f"❌ {self.player1.display_name} doesn't have enough chips to reload ({self.bet:,} needed)!",
                    ephemeral=True
                )
                return

            if not self.is_vs_bot and self.player2:
                p2_bal = await get_balance(self.player2.id)
                if p2_bal < self.bet:
                    await interaction.response.send_message(
                        f"❌ {self.player2.display_name} doesn't have enough chips to reload ({self.bet:,} needed)!",
                        ephemeral=True
                    )
                    return

            # Deduct bets for new game
            await add_balance(self.player1.id, -self.bet)
            if not self.is_vs_bot and self.player2:
                await add_balance(self.player2.id, -self.bet)

        await interaction.response.defer()

        # Swap who goes first on rematch
        new_p1 = self.player2 if (not self.is_vs_bot and self.player2) else self.player1
        new_p2 = self.player1 if (not self.is_vs_bot and self.player2) else None

        new_view = RussianRouletteView(
            cog=self.cog,
            player1=new_p1,
            player2=new_p2,
            bet=self.bet
        )
        buf = await asyncio.to_thread(render_roulette_gif, "spin", player_name=new_p1.display_name, pot=new_view.pot, round_num=1, chambers_left=6)
        file = discord.File(buf, filename="roulette.gif")
        embed = new_view.build_embed("playing", active_name=new_p1.display_name)
        content = f"🔄 **Reloaded!** 👉 First shot goes to {new_p1.mention}! Sweating bullets (1 in 6) 😰"
        msg = await interaction.followup.send(content=content, embed=embed, file=file, view=new_view)
        new_view.message = msg

    async def on_timeout(self):
        async with self.lock:
            if self.game_over:
                return
            self.game_over = True
            self._refunded = True
            self.clear_items()

            # Refund bets if unfinished
            if self.bet > 0:
                await add_balance(self.player1.id, self.bet)
                if not self.is_vs_bot and self.player2:
                    await add_balance(self.player2.id, self.bet)

            if self.message:
                try:
                    embed = discord.Embed(
                        title="⏱️ Russian Roulette Timed Out",
                        description="Duel abandoned. Any wagered chips have been refunded.",
                        color=discord.Color.dark_grey()
                    )
                    await self.message.edit(embed=embed, view=self)
                except Exception:
                    pass


class RussianRoulette(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="russianroulette", description="Play Russian Roulette with animated spinning cylinder, chips & standoffs!")
    @app_commands.describe(
        opponent="Optional friend to challenge (leave empty to duel FunBot AI)",
        bet="Number of chips to wager (minimum 0, or 10+ chips)"
    )
    async def russianroulette(
        self,
        interaction: discord.Interaction,
        opponent: Optional[discord.Member] = None,
        bet: int = 0
    ):
        if bet < 0:
            await interaction.response.send_message("❌ Bet cannot be negative.", ephemeral=True)
            return

        if 0 < bet < 10:
            await interaction.response.send_message("❌ Minimum bet is **10 chips** (or 0 for casual free play).", ephemeral=True)
            return

        if opponent and opponent.id == interaction.user.id:
            await interaction.response.send_message("❌ You cannot duel yourself! Leave opponent empty to challenge FunBot AI.", ephemeral=True)
            return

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

        # Case 1: Solo vs FunBot AI
        if opponent is None:
            await interaction.response.defer()

            if bet > 0:
                await add_balance(interaction.user.id, -bet)

            game_view = RussianRouletteView(
                cog=self,
                player1=interaction.user,
                player2=None,
                bet=bet
            )
            pot = bet * 2 if bet > 0 else 0
            buf = await asyncio.to_thread(render_roulette_gif, "spin", player_name=interaction.user.display_name, pot=pot, round_num=1, chambers_left=6)
            file = discord.File(buf, filename="roulette.gif")
            embed = game_view.build_embed("playing", active_name=interaction.user.display_name)
            content = f"👉 **The cylinder is spun! The revolver is in your hands, {interaction.user.mention}!** Pull the trigger when you dare 😰"
            msg = await interaction.followup.send(content=content, embed=embed, file=file, view=game_view)
            game_view.message = msg
            return

        # Case 2: 1v1 Against a Friend
        if bet > 0:
            opp_bal = await get_balance(opponent.id)
            if opp_bal < bet:
                await interaction.response.send_message(
                    f"❌ {opponent.mention} does not have enough chips to match your wager! (They have `{opp_bal:,}` chips).",
                    ephemeral=True
                )
                return

        invite_view = RouletteInviteView(challenger=interaction.user, opponent=opponent, bet=bet)
        pot = bet * 2 if bet > 0 else 0
        embed = discord.Embed(
            title="💀 Russian Roulette Standoff Challenge",
            description=(
                f"**{interaction.user.mention}** has challenged **{opponent.mention}** to Russian Roulette!\n\n"
                f"💰 **Wager:** `{bet:,}` chips each\n"
                f"🏆 **Survivor's Pot:** **`{pot:,}`** 🪙 chips\n\n"
                f"{opponent.mention}, do you dare accept the standoff?"
            ),
            color=discord.Color.dark_red() if bet > 0 else discord.Color.blurple()
        )
        embed.set_footer(text="Invitation expires in 60 seconds.")
        await interaction.response.send_message(content=opponent.mention, embed=embed, view=invite_view)

        await invite_view.wait()

        if not invite_view.accepted:
            return

        if bet > 0:
            await add_balance(interaction.user.id, -bet)
            await add_balance(opponent.id, -bet)

        game_view = RussianRouletteView(
            cog=self,
            player1=interaction.user,
            player2=opponent,
            bet=bet
        )
        buf = await asyncio.to_thread(render_roulette_gif, "spin", player_name=interaction.user.display_name, pot=pot, round_num=1, chambers_left=6)
        file = discord.File(buf, filename="roulette.gif")
        embed = game_view.build_embed("playing", active_name=interaction.user.display_name)
        orig_msg = await interaction.original_response()
        content = f"💀 **The standoff begins!** 👉 The revolver is handed to {interaction.user.mention}! Pull the trigger if you dare 😰"
        await orig_msg.edit(content=content, embed=embed, attachments=[file], view=game_view)
        game_view.message = orig_msg


async def setup(bot: commands.Bot):
    await bot.add_cog(RussianRoulette(bot))
