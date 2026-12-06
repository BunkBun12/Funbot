import discord
from discord import app_commands
from discord.ext import commands
import random
import logging
from typing import List, Tuple
from database.db import get_user, add_balance, record_game
from utils.card_renderer import render_cards_board

logger = logging.getLogger(__name__)

SUITS = ["♠️", "♥️", "♦️", "♣️"]
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]

class Card:
    def __init__(self, suit: str, rank: str):
        self.suit = suit
        self.rank = rank

    @property
    def value(self) -> int:
        if self.rank in ["J", "Q", "K"]:
            return 10
        if self.rank == "A":
            return 11
        return int(self.rank)

    def __str__(self) -> str:
        return f"{self.rank}{self.suit}"

class Deck:
    def __init__(self):
        self.cards: List[Card] = [Card(s, r) for s in SUITS for r in RANKS]
        random.shuffle(self.cards)

    def draw(self) -> Card:
        if not self.cards:
            self.cards = [Card(s, r) for s in SUITS for r in RANKS]
            random.shuffle(self.cards)
        return self.cards.pop()

def calculate_hand(hand: List[Card]) -> int:
    total = sum(c.value for c in hand)
    aces = sum(1 for c in hand if c.rank == "A")
    while total > 21 and aces > 0:
        total -= 10
        aces -= 1
    return total

class BlackjackView(discord.ui.View):
    def __init__(self, cog: "Blackjack", user: discord.User, bet: int):
        super().__init__(timeout=60.0)
        self.cog = cog
        self.user = user
        self.bet = bet
        self.deck = Deck()
        self.player_hand: List[Card] = []
        self.dealer_hand: List[Card] = []
        self.ended = False
        self._refunded = False
        self._payout_awarded = False

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception(f"[BlackjackView] Unhandled error during interaction callback for user {self.user.id}: {error}")
        self.ended = True
        for child in self.children:
            child.disabled = True
        self.stop()

        refunded = False
        if not self._refunded and not self._payout_awarded:
            self._refunded = True
            if self.bet > 0:
                try:
                    await add_balance(self.user.id, self.bet)
                    refunded = True
                except Exception as e:
                    logger.exception(f"[BlackjackView] Failed to refund wager to user {self.user.id}: {e}")

        embed = discord.Embed(
            title="⚠️ Blackjack Game Terminated",
            description=(
                "An unexpected error occurred while processing your Blackjack move.\n"
                + (f"Your active wager of **`{self.bet:,}`** chips has been refunded to your bankroll." if refunded else "The game session has been safely closed.")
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
            await interaction.response.send_message("⚠️ This is not your game! Start your own with `/blackjack`.", ephemeral=True)
            return False
        return True

    def start_new_round(self):
        self.deck = Deck()
        self.player_hand = [self.deck.draw(), self.deck.draw()]
        self.dealer_hand = [self.deck.draw(), self.deck.draw()]
        self.ended = False
        self._refunded = False
        self._payout_awarded = False
        self.clear_items()
        self.add_item(self.hit_button)
        self.add_item(self.stand_button)
        self.add_item(self.double_down_button)
        self.hit_button.disabled = False
        self.stand_button.disabled = False
        self.double_down_button.disabled = False

    def build_embed_and_file(self, result_line: str, color: discord.Color, hide_dealer: bool = True) -> Tuple[discord.Embed, discord.File]:
        player_score = calculate_hand(self.player_hand)
        dealer_score = calculate_hand(self.dealer_hand)
        dealer_score_str = f"{self.dealer_hand[0].value}" if hide_dealer else str(dealer_score)

        embed = discord.Embed(color=color)
        embed.set_author(name=self.user.display_name, icon_url=self.user.display_avatar.url)
        embed.description = (
            f"{result_line}\n\n"
            f"**Value: {player_score}** \u3000\u3000 **Value: {dealer_score_str}**\n\n"
            f"Cards remaining: {len(self.deck.cards)}"
        )

        img_buf = render_cards_board(self.player_hand, self.dealer_hand, hide_dealer=hide_dealer, status_text=result_line)
        file = discord.File(img_buf, filename="blackjack.jpg")
        embed.set_image(url="attachment://blackjack.jpg")
        return embed, file

    def set_ended_buttons(self):
        self.ended = True
        self.clear_items()
        self.add_item(self.play_again_button)
        self.add_item(self.hit_button)
        self.add_item(self.stand_button)
        self.add_item(self.double_down_button)
        self.play_again_button.disabled = False
        self.hit_button.disabled = True
        self.stand_button.disabled = True
        self.double_down_button.disabled = True

    async def on_timeout(self):
        if not self.ended:
            self.set_ended_buttons()
            self._payout_awarded = True
            await record_game(self.user.id, won=False)
            embed, file = self.build_embed_and_file(
                f"Result: Timed Out -{self.bet:,} chips",
                discord.Color.red(),
                hide_dealer=False
            )
            if hasattr(self, "message") and self.message:
                try:
                    await self.message.edit(embed=embed, attachments=[file], view=self)
                except Exception:
                    pass

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.primary, row=0)
    async def hit_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.ended:
            return
        await interaction.response.defer()

        self.double_down_button.disabled = True
        self.player_hand.append(self.deck.draw())
        player_score = calculate_hand(self.player_hand)

        if player_score > 21:
            # Bust
            self.set_ended_buttons()
            self._payout_awarded = True
            await record_game(self.user.id, won=False)
            embed, file = self.build_embed_and_file(
                f"Result: Loss -{self.bet:,} chips",
                discord.Color.red(),
                hide_dealer=False
            )
            await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
        elif player_score == 21:
            await self.finish_game(interaction)
        else:
            embed, file = self.build_embed_and_file(
                f"Result: In Play (Bet: {self.bet:,})",
                discord.Color.blurple(),
                hide_dealer=True
            )
            await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.secondary, row=0)
    async def stand_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.ended:
            return
        await interaction.response.defer()
        await self.finish_game(interaction)

    @discord.ui.button(label="Double Down", style=discord.ButtonStyle.secondary, row=0)
    async def double_down_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.ended:
            return

        user_data = await get_user(self.user.id)
        if user_data["balance"] < self.bet:
            await interaction.response.send_message("❌ Insufficient funds to Double Down!", ephemeral=True)
            return

        await interaction.response.defer()
        await add_balance(self.user.id, -self.bet)
        self.bet *= 2
        self._doubled = True
        self.player_hand.append(self.deck.draw())
        player_score = calculate_hand(self.player_hand)

        if player_score > 21:
            self.set_ended_buttons()
            self._payout_awarded = True
            await record_game(self.user.id, won=False)
            embed, file = self.build_embed_and_file(
                f"Result: Loss -{self.bet:,}",
                discord.Color.red(),
                hide_dealer=False
            )
            await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
            return

        await self.finish_game(interaction)

    @discord.ui.button(label="Play Again", style=discord.ButtonStyle.success, row=0)
    async def play_again_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_data = await get_user(self.user.id)
        # Reset bet to original if doubled down
        if hasattr(self, "_doubled") and self._doubled:
            self.bet = self.bet // 2
            self._doubled = False

        if user_data["balance"] < self.bet:
            await interaction.response.send_message(
                f"❌ You need at least **{self.bet:,}** chips to play again! Claim `/daily` or check `/balance`.",
                ephemeral=True
            )
            return

        await interaction.response.defer()
        # Deduct bet for new round
        await add_balance(self.user.id, -self.bet)
        self.start_new_round()

        # Check immediate 21
        p_score = calculate_hand(self.player_hand)
        d_score = calculate_hand(self.dealer_hand)

        if p_score == 21:
            self._payout_awarded = True
            if d_score == 21:
                await add_balance(self.user.id, self.bet)
                result_txt = "Result: Push (Tie)"
                color = discord.Color.light_grey()
            else:
                profit = int(self.bet * 2.0)
                payout = self.bet + profit
                await add_balance(self.user.id, payout)
                await record_game(self.user.id, won=True)
                result_txt = f"Result: Blackjack (2x)! +{profit:,}"
                color = discord.Color.gold()
            self.set_ended_buttons()
            embed, file = self.build_embed_and_file(result_txt, color, hide_dealer=False)
            await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
            return

        embed, file = self.build_embed_and_file(f"Result: In Play (Bet: {self.bet:,})", discord.Color.blurple(), hide_dealer=True)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    async def finish_game(self, interaction: discord.Interaction):
        self.set_ended_buttons()
        self._payout_awarded = True

        while calculate_hand(self.dealer_hand) < 17:
            self.dealer_hand.append(self.deck.draw())

        dealer_score = calculate_hand(self.dealer_hand)
        player_score = calculate_hand(self.player_hand)

        if dealer_score > 21:
            # Dealer bust: win 1.75x profit + your original bet back
            profit = int(self.bet * 1.75)
            payout = self.bet + profit
            await add_balance(self.user.id, payout)
            await record_game(self.user.id, won=True)
            result_txt = f"Result: Dealer bust (1.75x) +{profit:,}"
            color = discord.Color.green()
        elif player_score > dealer_score:
            # Player wins: win 1.75x profit + your original bet back
            profit = int(self.bet * 1.75)
            payout = self.bet + profit
            await add_balance(self.user.id, payout)
            await record_game(self.user.id, won=True)
            result_txt = f"Result: You Win (1.75x) +{profit:,}"
            color = discord.Color.green()
        elif dealer_score > player_score:
            await record_game(self.user.id, won=False)
            result_txt = f"Result: Loss -{self.bet:,}"
            color = discord.Color.red()
        else:
            await add_balance(self.user.id, self.bet)
            result_txt = "Result: Push (Tie)"
            color = discord.Color.light_grey()

        embed, file = self.build_embed_and_file(result_txt, color, hide_dealer=False)
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
        else:
            await interaction.response.edit_message(embed=embed, attachments=[file], view=self)


class Blackjack(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="blackjack", description="Play visual Blackjack with real cards and buttons!")
    @app_commands.describe(bet="Amount of chips to wager (minimum 10)")
    async def blackjack(self, interaction: discord.Interaction, bet: int):
        if bet < 10:
            await interaction.response.send_message("❌ Minimum bet for Blackjack is **10 chips**.", ephemeral=True)
            return

        user_data = await get_user(interaction.user.id)
        if user_data["balance"] < bet:
            await interaction.response.send_message(
                f"❌ Insufficient funds! You have **{user_data['balance']:,}** chips.",
                ephemeral=True
            )
            return

        await interaction.response.defer()

        # Deduct bet upfront
        await add_balance(interaction.user.id, -bet)

        view = BlackjackView(self, interaction.user, bet)
        view.start_new_round()

        p_score = calculate_hand(view.player_hand)
        d_score = calculate_hand(view.dealer_hand)

        if p_score == 21:
            if d_score == 21:
                await add_balance(interaction.user.id, bet)
                result_txt = "Result: Push (Tie)"
                color = discord.Color.light_grey()
            else:
                profit = int(bet * 2.0)
                payout = bet + profit
                await add_balance(interaction.user.id, payout)
                await record_game(interaction.user.id, won=True)
                result_txt = f"Result: Blackjack (2x)! +{profit:,}"
                color = discord.Color.gold()
            view.set_ended_buttons()
            embed, file = view.build_embed_and_file(result_txt, color, hide_dealer=False)
            msg = await interaction.followup.send(embed=embed, file=file, view=view)
            view.message = msg
            return

        refreshed_user = await get_user(interaction.user.id)
        if refreshed_user["balance"] < bet:
            view.double_down_button.disabled = True

        embed, file = view.build_embed_and_file(f"Result: In Play (Bet: {bet:,})", discord.Color.blurple(), hide_dealer=True)
        msg = await interaction.followup.send(embed=embed, file=file, view=view)
        view.message = msg

async def setup(bot: commands.Bot):
    await bot.add_cog(Blackjack(bot))
