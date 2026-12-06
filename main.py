import os
import asyncio
import logging
import discord
from discord.ext import commands
from dotenv import load_dotenv
from database.db import init_db

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("FunBot")

# Load environment variables
load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
raw_guild_ids = os.getenv("DEV_GUILD_ID", "")
DEV_GUILD_IDS = [int(gid.strip()) for gid in raw_guild_ids.split(",") if gid.strip().isdigit()]

class FunBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        # Slash commands and UI buttons work without privileged intents!
        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None,
            owner_ids={1377992926885445702},
            application_id=1573651769026674798
        )

    async def setup_hook(self):
        # 1. Initialize SQLite database
        logger.info("Initializing SQLite database...")
        await init_db()

        # 2. Load Cogs
        initial_extensions = [
            "cogs.economy",
            "cogs.blackjack",
            "cogs.mines",
            "cogs.tictactoe",
            "cogs.russian_roulette",
            "cogs.fun",
            "cogs.general",
        ]
        for ext in initial_extensions:
            try:
                await self.load_extension(ext)
                logger.info(f"Loaded extension: {ext}")
            except Exception as e:
                logger.error(f"Failed to load extension {ext}: {e}", exc_info=True)

        # 3. Synchronize Slash Commands
        # Sync global commands once so they work across all servers without duplicates
        try:
            synced_global = await self.tree.sync()
            logger.info(f"Synced {len(synced_global)} global command(s).")
        except Exception as e:
            logger.warning(f"Global sync note: {e}")

        # Clear any old guild-specific copies in DEV_GUILD_IDS so commands don't appear twice
        for gid in DEV_GUILD_IDS:
            try:
                guild_obj = discord.Object(id=gid)
                self.tree.clear_commands(guild=guild_obj)
                await self.tree.sync(guild=guild_obj)
                logger.info(f"Cleared duplicate guild-scoped commands for guild ID {gid}.")
            except Exception as e:
                logger.warning(f"Note clearing guild {gid}: {e}")

    async def on_ready(self):
        logger.info(f"Logged in as {self.user.name} ({self.user.id})")
        activity = discord.Activity(type=discord.ActivityType.playing, name="/blackjack | /help")
        await self.change_presence(status=discord.Status.online, activity=activity)
        guild_names = [f"{g.name} ({g.id})" for g in self.guilds]
        logger.info(f"Connected to {len(self.guilds)} server(s): {', '.join(guild_names) if guild_names else 'None (Invite required)'}")

        logger.info("Bot presence set and ready!")

    async def on_guild_join(self, guild: discord.Guild):
        logger.info(f"🎉 Bot joined new server: {guild.name} ({guild.id})")
        activity = discord.Activity(type=discord.ActivityType.playing, name="/blackjack | /help")
        await self.change_presence(status=discord.Status.online, activity=activity)

    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.command:
            logger.info(f"Command '{interaction.command.name}' executed by {interaction.user.name} ({interaction.user.id}) in #{getattr(interaction.channel, 'name', 'DM')}")

bot = FunBot()

@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: discord.app_commands.AppCommandError):
    logger.error(f"Command error in {interaction.command}: {error}", exc_info=True)
    msg = "❌ An unexpected error occurred while executing this command."
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)

async def main():
    if not TOKEN or TOKEN == "your_bot_token_here":
        logger.error("Error: DISCORD_TOKEN is missing or not set in .env!")
        print("\n" + "="*60)
        print("⚠️  MISSING DISCORD BOT TOKEN!")
        print("Please edit the `.env` file and replace `your_bot_token_here`")
        print("with your actual bot token from the Discord Developer Portal.")
        print("="*60 + "\n")
        return

    async with bot:
        await bot.start(TOKEN)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot shutdown by user.")
