import discord
from discord import app_commands
from discord.ext import commands
from datetime import datetime, timezone, timedelta
import random
import asyncio
import logging
from typing import Optional
from database.db import get_user, set_daily_claim, transfer, get_top_users, add_balance, set_balance, get_balance

logger = logging.getLogger(__name__)

DAILY_COOLDOWN = timedelta(hours=24)
DAILY_MIN = 250
DAILY_MAX = 500

class TradeConfirmView(discord.ui.View):
    """
    Interactive confirmation view for /trade.
    Guarantees duplicate processing of the same confirmation is strictly rejected
    via internal state flags, button disabling, and an asyncio Lock.
    """
    def __init__(self, sender: discord.Member | discord.User, receiver: discord.Member, amount: int, user_lock: asyncio.Lock):
        super().__init__(timeout=60.0)
        self.sender = sender
        self.receiver = receiver
        self.amount = amount
        self.user_lock = user_lock
        self._processed = False
        self._action_lock = asyncio.Lock()
        self.message: Optional[discord.Message | discord.InteractionMessage] = None

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[TradeConfirmView] Error during trade confirmation: {error}")
        async with self._action_lock:
            self._processed = True
            for child in self.children:
                child.disabled = True
            self.stop()
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(content="⚠️ An error occurred while processing this trade. The trade has been safely cancelled.", view=self)
            else:
                await interaction.response.send_message("⚠️ An error occurred while processing this trade. The trade has been safely cancelled.", ephemeral=True)
        except Exception:
            pass

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.sender.id:
            await interaction.response.send_message(
                f"❌ Only {self.sender.mention} can confirm or cancel this trade offer!",
                ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Confirm Trade", style=discord.ButtonStyle.success, emoji="✅")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        async with self._action_lock:
            # Prevent duplicate processing of the same trade confirmation
            if self._processed:
                if not interaction.response.is_done():
                    await interaction.response.send_message("⚠️ This trade has already been processed.", ephemeral=True)
                return
            self._processed = True

            # Disable buttons immediately to give visual feedback
            for child in self.children:
                child.disabled = True

            await interaction.response.defer()

            # Execute atomic conditional deduction under user lock
            async with self.user_lock:
                success = await transfer(self.sender.id, self.receiver.id, self.amount)

            if not success:
                embed = discord.Embed(
                    title="❌ Trade Failed",
                    description=f"Transfer could not be completed. You don't have enough chips to send **{self.amount:,}** 🪙.",
                    color=discord.Color.red()
                )
                self.stop()
                await interaction.edit_original_response(embed=embed, view=self)
                return

            embed = discord.Embed(
                title="🤝 Trade Completed",
                description=f"**{self.sender.mention}** transferred **`{self.amount:,}`** 🪙 chips to **{self.receiver.mention}**!",
                color=discord.Color.teal()
            )
            embed.set_footer(text="Public Player Trade • Verified Atomic")
            self.stop()
            await interaction.edit_original_response(embed=embed, view=self)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, emoji="✖️")
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        async with self._action_lock:
            if self._processed:
                if not interaction.response.is_done():
                    await interaction.response.send_message("⚠️ This trade has already been processed.", ephemeral=True)
                return
            self._processed = True

            for child in self.children:
                child.disabled = True
            self.stop()

            embed = discord.Embed(
                title="🚫 Trade Cancelled",
                description=f"Trade of **{self.amount:,}** 🪙 chips to **{self.receiver.mention}** was cancelled.",
                color=discord.Color.dark_grey()
            )
            if not interaction.response.is_done():
                await interaction.response.edit_message(embed=embed, view=self)
            else:
                await interaction.edit_original_response(embed=embed, view=self)

    async def on_timeout(self):
        async with self._action_lock:
            if self._processed:
                return
            self._processed = True
            for child in self.children:
                child.disabled = True

        if self.message:
            try:
                embed = discord.Embed(
                    title="⏰ Trade Timed Out",
                    description=f"The trade offer of **{self.amount:,}** 🪙 chips to **{self.receiver.mention}** expired.",
                    color=discord.Color.dark_grey()
                )
                await self.message.edit(embed=embed, view=self)
            except Exception:
                pass

class Economy(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._user_locks: dict[int, asyncio.Lock] = {}

    def _get_user_lock(self, user_id: int) -> asyncio.Lock:
        if user_id not in self._user_locks:
            self._user_locks[user_id] = asyncio.Lock()
        return self._user_locks[user_id]

    @app_commands.command(name="balance", description="Check your or another member's chip balance and stats.")
    @app_commands.describe(member="The member whose balance you want to check (defaults to you).")
    async def balance(self, interaction: discord.Interaction, member: discord.Member | None = None):
        target = member or interaction.user
        if target.bot:
            await interaction.response.send_message("🤖 Bots don't hold chips!", ephemeral=True)
            return

        user_data = await get_user(target.id)
        balance = user_data["balance"]
        wins = user_data["wins"]
        losses = user_data["losses"]
        total_games = wins + losses
        win_rate = f"{(wins / total_games * 100):.1f}%" if total_games > 0 else "N/A"

        embed = discord.Embed(
            title=f"💳 {target.display_name}'s Bankroll",
            color=discord.Color.gold()
        )
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(name="💰 Balance", value=f"**{balance:,}** chips", inline=False)
        embed.add_field(name="🏆 Total Wins", value=f"{wins:,}", inline=True)
        embed.add_field(name="💀 Total Losses", value=f"{losses:,}", inline=True)
        embed.add_field(name="📊 Win Rate", value=win_rate, inline=True)
        embed.set_footer(text="Play /blackjack, /slots, or /coinflip to earn more!")

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="daily", description="Claim your daily bonus chips (resets every 24 hours).")
    async def daily(self, interaction: discord.Interaction):
        user_data = await get_user(interaction.user.id)
        last_daily_str = user_data.get("last_daily")
        now = datetime.now(timezone.utc)

        if last_daily_str:
            last_daily = datetime.fromisoformat(last_daily_str)
            if now - last_daily < DAILY_COOLDOWN:
                remaining = DAILY_COOLDOWN - (now - last_daily)
                hours, remainder = divmod(int(remaining.total_seconds()), 3600)
                minutes, _ = divmod(remainder, 60)
                await interaction.response.send_message(
                    f"⏳ You have already claimed your daily reward! Please wait **{hours}h {minutes}m**.",
                    ephemeral=True
                )
                return

        reward = random.randint(DAILY_MIN, DAILY_MAX)
        new_balance = await set_daily_claim(interaction.user.id, reward)

        embed = discord.Embed(
            title="🎁 Daily Reward Claimed!",
            description=f"You collected **+{reward:,}** chips today!",
            color=discord.Color.green()
        )
        embed.add_field(name="Current Balance", value=f"🪙 **{new_balance:,}** chips", inline=False)
        embed.set_footer(text="Come back in 24 hours for another bonus!")

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="give", description="Transfer your chips to another player (Public).")
    @app_commands.describe(member="The member to send chips to", amount="Number of chips to transfer")
    async def give(self, interaction: discord.Interaction, member: discord.Member, amount: int):
        if member.id == interaction.user.id:
            await interaction.response.send_message("❌ You cannot send chips to yourself!", ephemeral=True)
            return
        if member.bot:
            await interaction.response.send_message("❌ You cannot send chips to a bot!", ephemeral=True)
            return
        if amount <= 0:
            await interaction.response.send_message("❌ Amount must be at least 1 chip.", ephemeral=True)
            return

        user_lock = self._get_user_lock(interaction.user.id)
        async with user_lock:
            success = await transfer(interaction.user.id, member.id, amount)
            if not success:
                await interaction.response.send_message(
                    f"❌ Transfer failed. You don't have enough chips to send **{amount:,}**.",
                    ephemeral=True
                )
                return

            embed = discord.Embed(
                title="🤝 Chip Transfer Successful",
                description=f"**{interaction.user.mention}** sent **`{amount:,}`** 🪙 chips to **{member.mention}**!",
                color=discord.Color.teal()
            )
            embed.set_footer(text="Public Player Trade • Verified Atomic")
            await interaction.response.send_message(embed=embed)

    @app_commands.command(name="trade", description="Trade your chips with another player with confirmation (Public).")
    @app_commands.describe(member="The player to trade chips to", amount="Number of chips to transfer")
    async def trade(self, interaction: discord.Interaction, member: discord.Member, amount: int):
        if member.id == interaction.user.id:
            await interaction.response.send_message("❌ You cannot send chips to yourself!", ephemeral=True)
            return
        if member.bot:
            await interaction.response.send_message("❌ You cannot send chips to a bot!", ephemeral=True)
            return
        if amount <= 0:
            await interaction.response.send_message("❌ Amount must be at least 1 chip.", ephemeral=True)
            return

        bal = await get_balance(interaction.user.id)
        if bal < amount:
            await interaction.response.send_message(
                f"❌ Transfer failed. You don't have enough chips to send **{amount:,}**. (Current balance: `{bal:,}`)",
                ephemeral=True
            )
            return

        user_lock = self._get_user_lock(interaction.user.id)
        view = TradeConfirmView(sender=interaction.user, receiver=member, amount=amount, user_lock=user_lock)

        embed = discord.Embed(
            title="🤝 Trade Confirmation",
            description=(
                f"Are you sure you want to trade **`{amount:,}`** 🪙 chips to **{member.mention}**?\n\n"
                f"• **Sender:** {interaction.user.mention} *(Balance: `{bal:,}` chips)*\n"
                f"• **Recipient:** {member.mention}\n"
                f"• **Amount:** **`{amount:,}`** chips"
            ),
            color=discord.Color.gold()
        )
        embed.set_footer(text="Click 'Confirm Trade' to finalize, or 'Cancel' to abort • Expires in 60s")

        await interaction.response.send_message(embed=embed, view=view)
        view.message = await interaction.original_response()

    @app_commands.command(name="leaderboard", description="View the top 10 richest members.")
    async def leaderboard(self, interaction: discord.Interaction):
        await interaction.response.defer()
        top_users = await get_top_users(limit=10)
        if not top_users:
            await interaction.followup.send("No users registered yet!", ephemeral=True)
            return

        medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
        lines = []

        for idx, row in enumerate(top_users):
            medal = medals[idx] if idx < len(medals) else f"**#{idx+1}**"
            user_obj = self.bot.get_user(row["user_id"])
            user_tag = user_obj.display_name if user_obj else f"User ID `{row['user_id']}`"
            lines.append(f"{medal} **{user_tag}** — 🪙 `{row['balance']:,}` chips *(W: {row['wins']} / L: {row['losses']})*")

        embed = discord.Embed(
            title="🏆 Server Wealth Leaderboard",
            description="\n".join(lines),
            color=discord.Color.gold()
        )
        embed.set_footer(text=f"Requested by {interaction.user.display_name}")
        await interaction.followup.send(embed=embed)

    async def _check_owner(self, interaction: discord.Interaction) -> bool:
        # Strictly restricted to your Discord account
        if interaction.user.id == 1377992926885445702:
            return True

        await interaction.response.send_message("❌ Only the Bot Owner can use this command.", ephemeral=True)
        return False

    @app_commands.command(name="addcoins", description="Add chips to a player's balance (Bot Owner only).")
    @app_commands.describe(user="The user to give chips to", amount="Number of chips to add")
    async def addcoins(self, interaction: discord.Interaction, user: discord.User, amount: int):
        if not await self._check_owner(interaction):
            return
        if amount <= 0:
            await interaction.response.send_message("❌ Amount must be positive.", ephemeral=True)
            return

        new_bal = await add_balance(user.id, amount)
        embed = discord.Embed(
            title="🪙 Chips Granted",
            description=f"Added **+{amount:,}** chips to {user.mention}!\n**New Balance:** `{new_bal:,}` chips",
            color=discord.Color.green()
        )
        embed.set_footer(text=f"Granted by Bot Owner {interaction.user.display_name}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="removecoins", description="Remove chips from a player's balance (Bot Owner only).")
    @app_commands.describe(user="The user to deduct chips from", amount="Number of chips to remove")
    async def removecoins(self, interaction: discord.Interaction, user: discord.User, amount: int):
        if not await self._check_owner(interaction):
            return
        if amount <= 0:
            await interaction.response.send_message("❌ Amount must be positive.", ephemeral=True)
            return

        user_data = await get_user(user.id)
        cur_bal = user_data["balance"]
        deduct = min(cur_bal, amount)
        new_bal = await add_balance(user.id, -deduct)

        embed = discord.Embed(
            title="💸 Chips Deducted",
            description=f"Removed **-{deduct:,}** chips from {user.mention}!\n**New Balance:** `{new_bal:,}` chips",
            color=discord.Color.red()
        )
        embed.set_footer(text=f"Deducted by Bot Owner {interaction.user.display_name}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="setcoins", description="Set a player's chip balance to an exact amount (Bot Owner only).")
    @app_commands.describe(user="The user whose balance to set", amount="The new exact balance")
    async def setcoins(self, interaction: discord.Interaction, user: discord.User, amount: int):
        if not await self._check_owner(interaction):
            return
        if amount < 0:
            await interaction.response.send_message("❌ Amount cannot be negative.", ephemeral=True)
            return

        new_bal = await set_balance(user.id, amount)
        embed = discord.Embed(
            title="⚙️ Balance Set",
            description=f"Set {user.mention}'s balance to **`{new_bal:,}`** chips!",
            color=discord.Color.blue()
        )
        embed.set_footer(text=f"Modified by Bot Owner {interaction.user.display_name}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(Economy(bot))
