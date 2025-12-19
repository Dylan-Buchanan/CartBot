import discord
from discord import app_commands
from discord.ext import commands
import random
import asyncio

class Gambling(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.active_crash_games = {} # user_id -> task

    async def ensure_user_exists(self, user_id):
        await self.bot.db.execute(
            "INSERT INTO users (discord_id) VALUES ($1) ON CONFLICT (discord_id) DO NOTHING",
            user_id
        )

    async def get_magnet_bonus(self, user_id):
        # Check for Cart Magnet item
        # Assuming item name is 'Cart Magnet'
        query = """
            SELECT quantity FROM user_item_inventory uii
            JOIN shop_items si ON uii.item_id = si.id
            WHERE uii.user_id = $1 AND si.name = 'Cart Magnet'
        """
        quantity = await self.bot.db.fetchval(query, user_id)
        return (quantity or 0) * 0.05

    @app_commands.command(name="cartgamble_roulette", description="Spin the roulette wheel")
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.describe(cart_type="Type of cart to bet", amount="Amount to bet")
    @app_commands.choices(cart_type=[
        app_commands.Choice(name="Wooden Cart", value=1),
        app_commands.Choice(name="Bronze Cart", value=2),
        app_commands.Choice(name="Silver Cart", value=3)
    ])
    async def roulette(self, interaction: discord.Interaction, cart_type: int, amount: int):
        if amount <= 0:
            await interaction.response.send_message("❌ Amount must be positive.", ephemeral=True)
            return

        await interaction.response.defer()
        user_id = interaction.user.id
        await self.ensure_user_exists(user_id)

        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():
                # Check balance
                balance = await conn.fetchval(
                    "SELECT quantity FROM user_inventory WHERE user_id = $1 AND cart_type_id = $2 FOR UPDATE",
                    user_id, cart_type
                )
                
                if not balance or balance < amount:
                    await interaction.followup.send("❌ You don't have enough carts!", ephemeral=True)
                    return

                # Deduct bet
                await conn.execute(
                    "UPDATE user_inventory SET quantity = quantity - $1 WHERE user_id = $2 AND cart_type_id = $3",
                    amount, user_id, cart_type
                )
                
                # Log bet
                await conn.execute(
                    "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
                    user_id, 'ROULETTE_BET', -amount, cart_type
                )

                # Calculate outcome
                win_chance = 0.75
                magnet_bonus = await self.get_magnet_bonus(user_id)
                # Does magnet increase win chance? "Chance of getting an extra cart...". 
                # Maybe not win chance. Let's stick to the plan "apply +5% per magnet".
                # If it's "extra cart", it might mean quantity multiplier.
                # But for roulette, let's say it increases win chance slightly? 
                # Or maybe it's for the "Game" loop.
                # Let's apply it to win chance here for fun, capped at 95%.
                win_chance = min(0.95, win_chance + magnet_bonus)

                if random.random() > win_chance:
                    await interaction.followup.send(f"💸 You lost {amount} carts...")
                    return

                # Determine prize
                roll = random.random()
                prize_type = 1
                prize_amount = 0
                
                if roll < 0.50: # Wooden
                    prize_type = 1
                    prize_amount = random.randint(1, 10)
                elif roll < 0.85: # Bronze (50+35=85)
                    prize_type = 2
                    prize_amount = random.randint(1, 5)
                else: # Silver
                    prize_type = 3
                    prize_amount = random.randint(1, 2)

                # Award prize
                await conn.execute(
                    """
                    INSERT INTO user_inventory (user_id, cart_type_id, quantity)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (user_id, cart_type_id)
                    DO UPDATE SET quantity = user_inventory.quantity + $3
                    """,
                    user_id, prize_type, prize_amount
                )
                
                # Log win
                await conn.execute(
                    "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
                    user_id, 'ROULETTE_WIN', prize_amount, prize_type
                )

                cart_names = {1: "Wooden Cart", 2: "Bronze Cart", 3: "Silver Cart"}
                await interaction.followup.send(f"🎉 You won **{prize_amount}x {cart_names[prize_type]}**!")

    @app_commands.command(name="cartgamble_shellgame", description="Pick a snail, win double!")
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.describe(cart_type="Type of cart to bet", amount="Amount to bet", choice="Pick 1, 2, or 3")
    @app_commands.choices(cart_type=[
        app_commands.Choice(name="Wooden Cart", value=1),
        app_commands.Choice(name="Bronze Cart", value=2),
        app_commands.Choice(name="Silver Cart", value=3)
    ])
    async def shellgame(self, interaction: discord.Interaction, cart_type: int, amount: int, choice: int):
        if amount <= 0:
            await interaction.response.send_message("❌ Amount must be positive.", ephemeral=True)
            return
        if choice not in [1, 2, 3]:
            await interaction.response.send_message("❌ Choice must be 1, 2, or 3.", ephemeral=True)
            return

        await interaction.response.defer()
        user_id = interaction.user.id
        await self.ensure_user_exists(user_id)

        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():
                balance = await conn.fetchval(
                    "SELECT quantity FROM user_inventory WHERE user_id = $1 AND cart_type_id = $2 FOR UPDATE",
                    user_id, cart_type
                )
                
                if not balance or balance < amount:
                    await interaction.followup.send("❌ You don't have enough carts!", ephemeral=True)
                    return

                await conn.execute(
                    "UPDATE user_inventory SET quantity = quantity - $1 WHERE user_id = $2 AND cart_type_id = $3",
                    amount, user_id, cart_type
                )
                
                # Log bet
                await conn.execute(
                    "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
                    user_id, 'SHELLGAME_BET', -amount, cart_type
                )

                winning_shell = random.randint(1, 3)
                
                if choice == winning_shell:
                    winnings = amount * 2
                    await conn.execute(
                        "UPDATE user_inventory SET quantity = quantity + $1 WHERE user_id = $2 AND cart_type_id = $3",
                        winnings, user_id, cart_type
                    )
                    # Log win
                    await conn.execute(
                        "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
                        user_id, 'SHELLGAME_WIN', winnings, cart_type
                    )
                    await interaction.followup.send(f"🎉 Correct! The diamond was under snail {winning_shell}. You won {winnings} carts!")
                else:
                    await interaction.followup.send(f"❌ Wrong! The diamond was under snail {winning_shell}. You lost {amount} carts.")

    # Crash game implementation requires a View for the Stop button
    class CrashView(discord.ui.View):
        def __init__(self, user_id, cog):
            super().__init__(timeout=60)
            self.user_id = user_id
            self.cog = cog
            self.stopped = False
            self.message = None

        @discord.ui.button(label="STOP", style=discord.ButtonStyle.danger)
        async def stop(self, interaction: discord.Interaction, button: discord.ui.Button):
            if interaction.user.id != self.user_id:
                await interaction.response.send_message("Not your game!", ephemeral=True)
                return
            
            self.stopped = True
            button.disabled = True
            await interaction.response.edit_message(view=self)
            self.stop() # Stop listening

    @app_commands.command(name="cartgamble_crash", description="Ride the multiplier!")
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.describe(cart_type="Type of cart to bet", amount="Amount to bet")
    @app_commands.choices(cart_type=[
        app_commands.Choice(name="Wooden Cart", value=1),
        app_commands.Choice(name="Bronze Cart", value=2),
        app_commands.Choice(name="Silver Cart", value=3)
    ])
    async def crash(self, interaction: discord.Interaction, cart_type: int, amount: int):
        if amount <= 0:
            await interaction.response.send_message("❌ Amount must be positive.", ephemeral=True)
            return

        if interaction.user.id in self.active_crash_games:
            await interaction.response.send_message("❌ You already have a crash game running!", ephemeral=True)
            return

        await interaction.response.defer()
        user_id = interaction.user.id
        await self.ensure_user_exists(user_id)

        # Deduct bet upfront
        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():
                balance = await conn.fetchval(
                    "SELECT quantity FROM user_inventory WHERE user_id = $1 AND cart_type_id = $2 FOR UPDATE",
                    user_id, cart_type
                )
                if not balance or balance < amount:
                    await interaction.followup.send("❌ You don't have enough carts!", ephemeral=True)
                    return
                
                await conn.execute(
                    "UPDATE user_inventory SET quantity = quantity - $1 WHERE user_id = $2 AND cart_type_id = $3",
                    amount, user_id, cart_type
                )
                
                # Log bet
                await conn.execute(
                    "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
                    user_id, 'CRASH_BET', -amount, cart_type
                )

        self.active_crash_games[user_id] = True
        
        view = self.CrashView(user_id, self)
        msg = await interaction.followup.send(f"🚀 Crash started! Multiplier: 1.0x\nBet: {amount}", view=view)
        view.message = msg

        multiplier = 1.0
        crashed = False

        while not view.stopped and not crashed:
            await asyncio.sleep(1)
            
            if view.stopped:
                break

            # 10% crash chance
            if random.random() < 0.10:
                crashed = True
                break
            
            multiplier += 0.1
            try:
                await msg.edit(content=f"🚀 Multiplier: {multiplier:.1f}x\nBet: {amount}")
            except:
                break # Message deleted

        del self.active_crash_games[user_id]

        if crashed:
            await msg.edit(content=f"💥 CRASHED at {multiplier:.1f}x! You lost {amount} carts.", view=None)
        elif view.stopped:
            winnings = int(amount * multiplier)
            await self.bot.db.execute(
                """
                INSERT INTO user_inventory (user_id, cart_type_id, quantity)
                VALUES ($1, $2, $3)
                ON CONFLICT (user_id, cart_type_id)
                DO UPDATE SET quantity = user_inventory.quantity + $3
                """,
                user_id, cart_type, winnings
            )
            
            # Log win
            await self.bot.db.execute(
                "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
                user_id, 'CRASH_WIN', winnings, cart_type
            )
            
            await msg.edit(content=f"🛑 Cashed out at {multiplier:.1f}x! You won {winnings} carts!", view=None)
        else:
            # Should not happen unless loop breaks unexpectedly
            pass

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(f"⏳ Cooldown! Try again in {error.retry_after:.1f}s", ephemeral=True)
        else:
            print(f"Gambling Error: {error}")
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ An error occurred.", ephemeral=True)

async def setup(bot):
    await bot.add_cog(Gambling(bot))
