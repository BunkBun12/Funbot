import discord
from discord import app_commands
from discord.ext import commands
import sys
import time

class General(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="help", description="Show all available slash commands and guides.")
    async def help(self, interaction: discord.Interaction):
        embed = discord.Embed(
            title="🎮 FunBot Commands Guide",
            description="Welcome to **FunBot**! Earn chips, challenge the dealer in Blackjack, and climb the leaderboard.",
            color=discord.Color.blurple()
        )

        embed.add_field(
            name="♠️ Blackjack & Casino",
            value=(
                "• `/blackjack <bet>` — Play Blackjack with interactive buttons (Hit, Stand, Double Down).\n"
                "• `/mines <bet> [mines]` — Play Minesweeper Casino! Pick safe gems and cash out.\n"
                "• `/slots <bet>` — Spin the 3-reel slot machine (up to 25x payout!).\n"
                "• `/coinflip <heads/tails> <bet>` — 50/50 flip to double your wager.\n"
                "• `/dice <bet>` — Roll two dice against the bot."
            ),
            inline=False
        )

        embed.add_field(
            name="🪙 Economy & Balance",
            value=(
                "• `/balance [member]` — View your or another member's bankroll and win/loss stats.\n"
                "• `/daily` — Claim 250 - 500 free chips every 24 hours.\n"
                "• `/give <member> <amount>` — Send chips to a friend.\n"
                "• `/leaderboard` — View the top 10 richest players in the server."
            ),
            inline=False
        )

        embed.add_field(
            name="🕹️ Fun & Party",
            value=(
                "• `/russianroulette [opponent] [bet]` — High-stakes revolver standoff with animated cylinder!\n"
                "• `/tictactoe [opponent] [bet]` — Play Tic-Tac-Toe against a friend or the bot!\n"
                "• `/rps <rock/paper/scissors> [bet]` — Play Rock-Paper-Scissors against the bot.\n"
                "• `/ping` — Check bot response latency.\n"
                "• `/info` — View bot details and runtime info."
            ),
            inline=False
        )

        embed.set_footer(text="Tip: Everyone starts with 1,000 free chips! Claim /daily to keep playing.")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="ping", description="Check the bot latency and responsiveness.")
    async def ping(self, interaction: discord.Interaction):
        start_time = time.perf_counter()
        await interaction.response.defer()
        api_latency_ms = round((time.perf_counter() - start_time) * 1000)
        gateway_ms = round(self.bot.latency * 1000)

        embed = discord.Embed(
            title="🏓 Pong! Bot Responsiveness",
            color=discord.Color.green()
        )
        embed.add_field(
            name="⚡ Local Execution Time",
            value=f"**`{api_latency_ms} ms`** *(Instant!)*",
            inline=True
        )
        embed.add_field(
            name="🌐 Discord Gateway WebSocket",
            value=f"**`{gateway_ms} ms`** *(India ↔ US Gateway)*",
            inline=True
        )
        embed.add_field(
            name="📊 System Status",
            value="🟢 **100% Operational & Responsive**",
            inline=False
        )
        embed.set_footer(text="Gateway ping is standard physical light-in-fiber round trip to Discord US servers.")
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="info", description="View bot and system information.")
    async def info(self, interaction: discord.Interaction):
        embed = discord.Embed(
            title="🤖 FunBot Information",
            color=discord.Color.blue()
        )
        embed.add_field(name="Servers", value=str(len(self.bot.guilds)), inline=True)
        embed.add_field(name="discord.py", value=discord.__version__, inline=True)
        embed.add_field(name="Python", value=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}", inline=True)
        embed.set_footer(text="Created for high-stakes server fun!")
        await interaction.response.send_message(embed=embed)

    async def _check_owner(self, interaction: discord.Interaction) -> bool:
        # Strictly restricted to your Discord account
        if interaction.user.id == 1377992926885445702:
            return True

        await interaction.response.send_message("❌ Only the Bot Owner can use this command.", ephemeral=True)
        return False

    @app_commands.command(name="leaveserver", description="Make the bot leave a server (Bot Owner only).")
    @app_commands.describe(guild_id="The Server ID to leave")
    async def leaveserver(self, interaction: discord.Interaction, guild_id: str):
        if not await self._check_owner(interaction):
            return

        clean_id = guild_id.strip()
        if not clean_id.isdigit():
            await interaction.response.send_message("❌ Invalid Server ID provided.", ephemeral=True)
            return

        guild = self.bot.get_guild(int(clean_id))
        if not guild:
            await interaction.response.send_message(f"❌ The bot is not currently in a server with ID `{clean_id}`.", ephemeral=True)
            return

        guild_name = guild.name
        await guild.leave()
        await interaction.response.send_message(f"👋 Successfully left server **{guild_name}** (`{clean_id}`)!", ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(General(bot))
