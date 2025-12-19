import discord
import os
import asyncio
from discord.ext import commands
from dotenv import load_dotenv
from utils.db import Database

# Load local .env file
load_dotenv()

class AbusementBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True # Required for your game loop
        intents.members = True         # Required for nickname management

        super().__init__(
            command_prefix="!", 
            intents=intents,
            help_command=None
        )
        self.db = Database()

    async def on_tree_error(self, interaction: discord.Interaction, error: discord.app_commands.AppCommandError):
        if isinstance(error, discord.app_commands.CommandOnCooldown):
            await interaction.response.send_message(f"⏳ Cooldown! Try again in {error.retry_after:.1f}s", ephemeral=True)
        elif isinstance(error, discord.app_commands.MissingPermissions):
            await interaction.response.send_message("❌ You don't have permission to use this command.", ephemeral=True)
        else:
            print(f"Unhandled Error: {error}")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ An unexpected error occurred.", ephemeral=True)

    async def setup_hook(self):
        # 1. Connect to Database
        await self.db.create_pool()
        
        # Set global error handler
        self.tree.on_error = self.on_tree_error
        
        # 2. Load Cogs
        for filename in os.listdir('./cogs'):
            if filename.endswith('.py'):
                await self.load_extension(f'cogs.{filename[:-3]}')

        # 3. INSTANT SYNC
        MY_GUILD = discord.Object(id=1162130495014977670) 
        
        self.tree.copy_global_to(guild=MY_GUILD)
        await self.tree.sync(guild=MY_GUILD)
        
        print(f"✅ Slash commands synced to guild {MY_GUILD.id}")

    async def on_ready(self):
        print(f'🤖 Logged in as {self.user} (ID: {self.user.id})')

    async def close(self):
        await self.db.close()
        await super().close()

# Run the Bot
async def main():
    bot = AbusementBot()
    async with bot:
        await bot.start(os.getenv("DISCORD_TOKEN"))

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        # Handle graceful shutdown here
        pass