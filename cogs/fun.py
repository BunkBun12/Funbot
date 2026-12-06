import discord
from discord import app_commands
from discord.ext import commands
import random
import asyncio
import logging
from typing import Tuple
from database.db import get_user, get_balance, add_balance, record_game
from utils.slot_renderer import render_slot_machine, SYMBOL_NAMES

logger = logging.getLogger(__name__)

SLOT_SYMBOLS = ["seven", "bar", "bell", "coconut", "pear", "watermelon", "orange", "cherry"]
SLOT_WEIGHTS = [6, 9, 12, 16, 18, 20, 22, 25]

DICE_EMOJIS = {
    1: "⚀",
    2: "⚁",
    3: "⚂",
    4: "⚃",
    5: "⚄",
    6: "⚅"
}

def calculate_slot_payout(reels: list, bet: int) -> Tuple[float, str]:
    r1, r2, r3 = reels
    multiplier = 0.0
    name = ""

    if r1 == r2 == r3:
        if r1 == "seven":
            multiplier = 50.0
            name = "🔥 JACKPOT! 3x SEVENS! 🔥"
        elif r1 == "bar":
            multiplier = 25.0
            name = "💎 3x BARS MEGA WIN! 💎"
        elif r1 == "bell":
            multiplier = 15.0
            name = "🔔 3x BELLS! 🔔"
        elif r1 == "coconut":
            multiplier = 10.0
            name = "🥥 3x COCONUTS! 🥥"
        elif r1 == "pear":
            multiplier = 8.0
            name = "🍐 3x PEARS! 🍐"
        elif r1 == "watermelon":
            multiplier = 6.0
            name = "🍉 3x WATERMELONS! 🍉"
        elif r1 == "orange":
            multiplier = 5.0
            name = "🍊 3x ORANGES! 🍊"
        elif r1 == "cherry":
            multiplier = 4.0
            name = "🍒 3x CHERRIES! 🍒"
    elif (r1 == r2 == "seven" and r3 == "bar") or (r2 == r3 == "seven" and r1 == "bar"):
        multiplier = 3.0
        name = "✨ 77 BAR Special! ✨"
    elif r1 == r2 or r2 == r3 or r1 == r3:
        multiplier = 1.5
        name = "✨ Double Match! ✨"
    elif "cherry" in reels:
        multiplier = 1.0
        name = "🍒 Cherry Return! 🍒"

    return multiplier, name

class CoinFlipView(discord.ui.View):
    def __init__(self, cog: "Fun", user: discord.User, bet: int, last_choice: str):
        super().__init__(timeout=90.0)
        self.cog = cog
        self.user = user
        self.bet = bet
        self.last_choice = last_choice
        other_choice = "tails" if last_choice == "heads" else "heads"

        self.flip_again_btn = discord.ui.Button(
            style=discord.ButtonStyle.success,
            label=f"Flip Again ({last_choice.capitalize()})",
            emoji="🪙"
        )
        self.flip_again_btn.callback = self.on_flip_again
        self.add_item(self.flip_again_btn)

        self.switch_btn = discord.ui.Button(
            style=discord.ButtonStyle.primary,
            label=f"Switch to {other_choice.capitalize()}",
            emoji="🔄"
        )
        self.switch_btn.callback = self.on_switch
        self.add_item(self.switch_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("❌ This is not your coin flip! Start one with `/coinflip`.", ephemeral=True)
            return False
        return True

    async def on_flip_again(self, interaction: discord.Interaction):
        await self.cog.run_coinflip_game(interaction, self.last_choice, self.bet)

    async def on_switch(self, interaction: discord.Interaction):
        new_choice = "tails" if self.last_choice == "heads" else "heads"
        await self.cog.run_coinflip_game(interaction, new_choice, self.bet)

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[CoinFlipView] Error during coin flip interaction: {error}")
        for child in self.children:
            child.disabled = True
        self.stop()
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message("⚠️ An error occurred while processing your coin flip.", ephemeral=True)
        except Exception:
            pass


class SlotsView(discord.ui.View):
    def __init__(self, cog: "Fun", user: discord.User, bet: int):
        super().__init__(timeout=60.0)
        self.cog = cog
        self.user = user
        self.bet = bet
        self._spin_active = False

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[SlotsView] Error during slots spin: {error}")
        for child in self.children:
            child.disabled = True
        self.stop()
        refunded = False
        if getattr(self, "_spin_active", False):
            self._spin_active = False
            try:
                await add_balance(self.user.id, self.bet)
                refunded = True
            except Exception as e:
                logger.exception(f"[SlotsView] Failed to refund bet to {self.user.id}: {e}")

        embed = discord.Embed(
            title="⚠️ Slot Machine Error",
            description=(
                "An unexpected error occurred while spinning the slot machine.\n"
                + (f"Your wager of **`{self.bet:,}`** chips has been refunded to your bankroll." if refunded else "The machine has been safely stopped.")
            ),
            color=discord.Color.orange()
        )
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(embed=embed, attachments=[], view=self)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except Exception:
            pass

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("⚠️ Start your own game with `/slots`!", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Spin Again", style=discord.ButtonStyle.success, emoji="🎰")
    async def spin_again(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_data = await get_user(self.user.id)
        if user_data["balance"] < self.bet:
            await interaction.response.send_message(
                f"❌ You need at least **{self.bet:,}** chips to spin again! Claim `/daily` or check `/balance`.",
                ephemeral=True
            )
            return

        # Deduct bet
        self._spin_active = True
        await add_balance(self.user.id, -self.bet)

        # Spin reels
        reel1 = random.choices(SLOT_SYMBOLS, weights=SLOT_WEIGHTS, k=1)[0]
        reel2 = random.choices(SLOT_SYMBOLS, weights=SLOT_WEIGHTS, k=1)[0]
        reel3 = random.choices(SLOT_SYMBOLS, weights=SLOT_WEIGHTS, k=1)[0]
        middle = [reel1, reel2, reel3]

        multiplier, payout_name = calculate_slot_payout(middle, self.bet)

        if multiplier > 0:
            winnings = int(self.bet * multiplier)
            profit = winnings - self.bet
            new_bal = await add_balance(self.user.id, winnings)
            await record_game(self.user.id, won=True)
            status_banner = f"{payout_name} (+{profit:,})" if profit > 0 else f"{payout_name} (Bet returned)"
            color = discord.Color.gold()
        else:
            winnings = 0
            new_bal = await get_balance(self.user.id)
            await record_game(self.user.id, won=False)
            status_banner = f"No match! -{self.bet:,}"
            color = discord.Color.red()

        self._spin_active = False

        buf = render_slot_machine(credits_val=new_bal, prize_val=winnings, reel_middle=middle, status_text=status_banner)
        file = discord.File(buf, filename="slots.jpg")

        embed = discord.Embed(color=color)
        embed.set_author(name=f"{self.user.display_name}'s Slot Machine", icon_url=self.user.display_avatar.url)
        embed.description = f"**{status_banner}**\nBet: **{self.bet:,}** chips • Multiplier: **{multiplier}x**"
        embed.set_image(url="attachment://slots.jpg")

        await interaction.response.edit_message(embed=embed, attachments=[file], view=self)


class Fun(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="slots", description="Spin the visual retro slot machine and test your luck!")
    @app_commands.describe(bet="Amount of chips to wager (minimum 10)")
    async def slots(self, interaction: discord.Interaction, bet: int):
        if bet < 10:
            await interaction.response.send_message("❌ Minimum bet for slots is **10 chips**.", ephemeral=True)
            return

        user_data = await get_user(interaction.user.id)
        if user_data["balance"] < bet:
            await interaction.response.send_message(
                f"❌ Insufficient funds! You have **{user_data['balance']:,}** chips.",
                ephemeral=True
            )
            return

        await interaction.response.defer()

        # Deduct bet
        await add_balance(interaction.user.id, -bet)

        reel1 = random.choices(SLOT_SYMBOLS, weights=SLOT_WEIGHTS, k=1)[0]
        reel2 = random.choices(SLOT_SYMBOLS, weights=SLOT_WEIGHTS, k=1)[0]
        reel3 = random.choices(SLOT_SYMBOLS, weights=SLOT_WEIGHTS, k=1)[0]
        middle = [reel1, reel2, reel3]

        multiplier, payout_name = calculate_slot_payout(middle, bet)

        if multiplier > 0:
            winnings = int(bet * multiplier)
            profit = winnings - bet
            new_bal = await add_balance(interaction.user.id, winnings)
            await record_game(interaction.user.id, won=True)
            status_banner = f"{payout_name} (+{profit:,})" if profit > 0 else f"{payout_name} (Bet returned)"
            color = discord.Color.gold()
        else:
            winnings = 0
            new_bal = await get_balance(interaction.user.id)
            await record_game(interaction.user.id, won=False)
            status_banner = f"No match! -{bet:,}"
            color = discord.Color.red()

        buf = await asyncio.to_thread(render_slot_machine, credits_val=new_bal, prize_val=winnings, reel_middle=middle, status_text=status_banner)
        file = discord.File(buf, filename="slots.jpg")

        embed = discord.Embed(color=color)
        embed.set_author(name=f"{interaction.user.display_name}'s Slot Machine", icon_url=interaction.user.display_avatar.url)
        embed.description = f"**{status_banner}**\nBet: **{bet:,}** chips • Multiplier: **{multiplier}x**"
        embed.set_image(url="attachment://slots.jpg")

        view = SlotsView(self, interaction.user, bet)
        msg = await interaction.followup.send(embed=embed, file=file, view=view)
        view.message = msg

    async def run_coinflip_game(self, interaction: discord.Interaction, choice_val: str, bet: int):
        if not interaction.response.is_done():
            await interaction.response.defer()

        user_bal = await get_balance(interaction.user.id)
        if user_bal < bet:
            msg = f"❌ Insufficient funds! You have **{user_bal:,}** chips, but need **{bet:,}**."
            await interaction.followup.send(msg, ephemeral=True)
            return

        # Deduct bet upfront
        await add_balance(interaction.user.id, -bet)

        outcome = random.choice(["heads", "tails"])
        won = (outcome == choice_val)
        choice_name = choice_val.capitalize()
        outcome_name = outcome.capitalize()

        if won:
            winnings = bet * 2
            new_bal = await add_balance(interaction.user.id, winnings)
            await record_game(interaction.user.id, won=True)
            color = discord.Color.gold()
            title = "🎉 Coin Flip — You Won!"
            desc = (
                f"The coin was flipped and landed on **{outcome_name}**!\n"
                f"You called **{choice_name}** and won **`+{bet:,}`** chips!"
            )
        else:
            new_bal = await get_balance(interaction.user.id)
            await record_game(interaction.user.id, won=False)
            color = discord.Color.red()
            title = "💀 Coin Flip — You Lost!"
            desc = (
                f"The coin was flipped and landed on **{outcome_name}**!\n"
                f"You called **{choice_name}** and lost **`-{bet:,}`** chips."
            )

        gif_path = f"assets/coinflip_{outcome}.gif"
        file = discord.File(gif_path, filename="coinflip.gif")

        embed = discord.Embed(title=title, description=desc, color=color)
        embed.set_image(url="attachment://coinflip.gif")
        embed.add_field(name="💰 Initial Wager", value=f"`{bet:,}` chips", inline=True)
        if won:
            embed.add_field(name="🏆 Total Payout", value=f"**`+{bet * 2:,}`** chips", inline=True)
            embed.add_field(name="✨ Net Profit", value=f"**`+{bet:,}`** chips", inline=True)
        else:
            embed.add_field(name="💀 Loss", value=f"**`-{bet:,}`** chips", inline=True)
        embed.add_field(name="💳 New Bankroll", value=f"**`{new_bal:,}`** chips", inline=True)
        embed.set_footer(text=f"Player: {interaction.user.display_name} • Click below to flip again!")

        view = CoinFlipView(self, interaction.user, bet, choice_val)
        await interaction.followup.send(embed=embed, file=file, view=view)

    @app_commands.command(name="coinflip", description="Flip an animated coin with custom Head & Tail artwork!")
    @app_commands.describe(choice="Call heads or tails", bet="Chips to wager (minimum 10)")
    @app_commands.choices(choice=[
        app_commands.Choice(name="Heads", value="heads"),
        app_commands.Choice(name="Tails", value="tails")
    ])
    async def coinflip(self, interaction: discord.Interaction, choice: app_commands.Choice[str], bet: int):
        if bet < 10:
            await interaction.response.send_message("❌ Minimum bet is **10 chips**.", ephemeral=True)
            return

        await self.run_coinflip_game(interaction, choice.value, bet)

    @app_commands.command(name="rps", description="Challenge the bot to Rock, Paper, Scissors.")
    @app_commands.describe(choice="Your move", bet="Chips to wager (minimum 0)")
    @app_commands.choices(choice=[
        app_commands.Choice(name="🪨 Rock", value="rock"),
        app_commands.Choice(name="📄 Paper", value="paper"),
        app_commands.Choice(name="✂️ Scissors", value="scissors")
    ])
    async def rps(self, interaction: discord.Interaction, choice: app_commands.Choice[str], bet: int = 0):
        if bet < 0:
            await interaction.response.send_message("❌ Bet cannot be negative.", ephemeral=True)
            return

        if bet > 0:
            user_data = await get_user(interaction.user.id)
            if user_data["balance"] < bet:
                await interaction.response.send_message(
                    f"❌ Insufficient funds! You have **{user_data['balance']:,}** chips.",
                    ephemeral=True
                )
                return
            await add_balance(interaction.user.id, -bet)

        emojis = {"rock": "🪨 Rock", "paper": "📄 Paper", "scissors": "✂️ Scissors"}
        bot_choice = random.choice(["rock", "paper", "scissors"])

        if choice.value == bot_choice:
            result = "draw"
        elif (choice.value == "rock" and bot_choice == "scissors") or \
             (choice.value == "paper" and bot_choice == "rock") or \
             (choice.value == "scissors" and bot_choice == "paper"):
            result = "win"
        else:
            result = "loss"

        if result == "win":
            if bet > 0:
                await add_balance(interaction.user.id, bet * 2)
                await record_game(interaction.user.id, won=True)
                payout_txt = f"You won **+{bet:,}** chips!"
            else:
                await record_game(interaction.user.id, won=True)
                payout_txt = "Great job!"
            embed = discord.Embed(
                title="🏆 You Won Rock-Paper-Scissors!",
                description=f"You chose **{emojis[choice.value]}**\nBot chose **{emojis[bot_choice]}**\n\n{payout_txt}",
                color=discord.Color.green()
            )
        elif result == "loss":
            if bet > 0:
                await record_game(interaction.user.id, won=False)
                payout_txt = f"You lost **{bet:,}** chips."
            else:
                await record_game(interaction.user.id, won=False)
                payout_txt = "Better luck next round!"
            embed = discord.Embed(
                title="💀 Bot Won Rock-Paper-Scissors!",
                description=f"You chose **{emojis[choice.value]}**\nBot chose **{emojis[bot_choice]}**\n\n{payout_txt}",
                color=discord.Color.red()
            )
        else:
            if bet > 0:
                await add_balance(interaction.user.id, bet)
                payout_txt = "Your bet was returned."
            else:
                payout_txt = "Great minds think alike!"
            embed = discord.Embed(
                title="🤝 It's a Tie!",
                description=f"Both chose **{emojis[choice.value]}**!\n\n{payout_txt}",
                color=discord.Color.light_grey()
            )

        embed.set_footer(text=f"Player: {interaction.user.display_name}")
        await interaction.response.send_message(embed=embed)

    async def run_dice_game(self, interaction: discord.Interaction, bet: int):
        # Deduct bet upfront
        await add_balance(interaction.user.id, -bet)

        p_d1, p_d2 = random.randint(1, 6), random.randint(1, 6)
        b_d1, b_d2 = random.randint(1, 6), random.randint(1, 6)
        player_total = p_d1 + p_d2
        bot_total = b_d1 + b_d2

        user_name = interaction.user.display_name

        # Frame 0: Start rolling
        embed = discord.Embed(
            title="🎲 High-Stakes Dice Duel",
            description=(
                f"**{user_name}'s Roll:** 🔄 *Rolling die 1...*\n"
                f"**FunBot's Roll:** ⏳ *Waiting...*\n\n"
                f"💰 **Bet:** `{bet:,}` chips"
            ),
            color=discord.Color.blurple()
        )
        embed.set_footer(text="Let the dice roll...")

        if interaction.response.is_done():
            msg = await interaction.followup.send(embed=embed)
        else:
            await interaction.response.send_message(embed=embed)
            msg = await interaction.original_response()

        # Frame 1: Player Die 1 lands (~0.8s)
        await asyncio.sleep(0.8)
        embed.description = (
            f"**{user_name}'s Roll:** {DICE_EMOJIS[p_d1]} `({p_d1})` + 🔄 *Rolling die 2...*\n"
            f"**FunBot's Roll:** ⏳ *Waiting...*\n\n"
            f"💰 **Bet:** `{bet:,}` chips"
        )
        await msg.edit(embed=embed)

        # Frame 2: Player Die 2 lands (~0.8s)
        await asyncio.sleep(0.8)
        embed.description = (
            f"**{user_name}'s Roll:** {DICE_EMOJIS[p_d1]} {DICE_EMOJIS[p_d2]} = **`{player_total}`**! 🔥\n"
            f"**FunBot's Roll:** 🔄 *Rolling die 1...*\n\n"
            f"💰 **Bet:** `{bet:,}` chips"
        )
        await msg.edit(embed=embed)

        # Frame 3: Bot Die 1 lands (~0.8s)
        await asyncio.sleep(0.8)
        embed.description = (
            f"**{user_name}'s Roll:** {DICE_EMOJIS[p_d1]} {DICE_EMOJIS[p_d2]} = **`{player_total}`**!\n"
            f"**FunBot's Roll:** {DICE_EMOJIS[b_d1]} `({b_d1})` + 🔄 *Rolling die 2...*\n\n"
            f"💰 **Bet:** `{bet:,}` chips"
        )
        await msg.edit(embed=embed)

        # Frame 4: Bot Die 2 lands and Final Result (~0.8s)
        await asyncio.sleep(0.8)
        player_display = f"{DICE_EMOJIS[p_d1]} {DICE_EMOJIS[p_d2]} = **`{player_total}`**"
        bot_display = f"{DICE_EMOJIS[b_d1]} {DICE_EMOJIS[b_d2]} = **`{bot_total}`**"

        view = DiceView(cog=self, user_id=interaction.user.id, user_name=user_name, bet=bet)

        if player_total > bot_total:
            winnings = bet * 2
            new_bal = await add_balance(interaction.user.id, winnings)
            await record_game(interaction.user.id, won=True)
            embed.title = "🎉 Dice Duel — You Won!"
            embed.color = discord.Color.green()
            embed.description = (
                f"**{user_name}'s Roll:** {player_display}\n"
                f"**FunBot's Roll:** {bot_display}\n\n"
                f"✨ **You won `+{bet:,}` chips!**\n"
                f"💳 **New Balance:** `{new_bal:,}` chips"
            )
        elif player_total < bot_total:
            new_bal = await get_balance(interaction.user.id)
            await record_game(interaction.user.id, won=False)
            embed.title = "💀 Dice Duel — Bot Won!"
            embed.color = discord.Color.red()
            embed.description = (
                f"**{user_name}'s Roll:** {player_display}\n"
                f"**FunBot's Roll:** {bot_display}\n\n"
                f"💸 **You lost `-{bet:,}` chips.**\n"
                f"💳 **Remaining Balance:** `{new_bal:,}` chips"
            )
        else:
            new_bal = await add_balance(interaction.user.id, bet)
            embed.title = "🤝 Dice Duel — It's a Tie!"
            embed.color = discord.Color.light_grey()
            embed.description = (
                f"**{user_name}'s Roll:** {player_display}\n"
                f"**FunBot's Roll:** {bot_display}\n\n"
                f"🤝 **Both rolled `{player_total}`! Bet refunded.**\n"
                f"💳 **Balance:** `{new_bal:,}` chips"
            )

        embed.set_footer(text=f"Player: {user_name} • Click 'Roll Again' to rematch!")
        await msg.edit(embed=embed, view=view)

    @app_commands.command(name="dice", description="Roll two dice one-by-one against the bot.")
    @app_commands.describe(bet="Chips to wager (minimum 10)")
    async def dice(self, interaction: discord.Interaction, bet: int):
        if bet < 10:
            await interaction.response.send_message("❌ Minimum bet is **10 chips**.", ephemeral=True)
            return

        user_data = await get_user(interaction.user.id)
        if user_data["balance"] < bet:
            await interaction.response.send_message(
                f"❌ Insufficient funds! You have **{user_data['balance']:,}** chips.",
                ephemeral=True
            )
            return

        await self.run_dice_game(interaction, bet)

class DiceView(discord.ui.View):
    def __init__(self, cog: "Fun", user_id: int, user_name: str, bet: int):
        super().__init__(timeout=120.0)
        self.add_item(DicePlayAgainButton(cog=cog, user_id=user_id, user_name=user_name, bet=bet))

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[DiceView] Error in dice view: {error}")
        for child in self.children:
            child.disabled = True
        self.stop()
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message("⚠️ An error occurred during the dice duel.", ephemeral=True)
        except Exception:
            pass


class DicePlayAgainButton(discord.ui.Button):
    def __init__(self, cog: "Fun", user_id: int, user_name: str, bet: int):
        super().__init__(style=discord.ButtonStyle.primary, label="Roll Again", emoji="🎲")
        self.cog = cog
        self.user_id = user_id
        self.user_name = user_name
        self.bet = bet

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ This is not your game! Start your own with `/dice`.", ephemeral=True)
            return

        user_data = await get_user(self.user_id)
        if user_data["balance"] < self.bet:
            await interaction.response.send_message(
                f"❌ Insufficient funds! You have **{user_data['balance']:,}** chips, but need **{self.bet:,}**.",
                ephemeral=True
            )
            return

        await self.cog.run_dice_game(interaction, self.bet)

async def setup(bot: commands.Bot):
    await bot.add_cog(Fun(bot))
