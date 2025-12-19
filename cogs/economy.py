import discord
from discord import app_commands
from discord.ext import commands

class Economy(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def ensure_user_exists(self, user_id):
        """Helper to make sure user is in the DB before transaction."""
        await self.bot.db.execute(
            "INSERT INTO users (discord_id) VALUES ($1) ON CONFLICT (discord_id) DO NOTHING",
            user_id
        )
        # Initialize inventory for all cart types
        await self.bot.db.execute("""
            INSERT INTO user_inventory (user_id, cart_type_id, quantity)
            SELECT $1, id, 0 FROM cart_types
            ON CONFLICT (user_id, cart_type_id) DO NOTHING
        """, user_id)

    @app_commands.command(name="carts", description="Check your cart inventory")
    async def carts(self, interaction: discord.Interaction):
        await interaction.response.defer() # Acknowledge command so it doesn't timeout
        
        user_id = interaction.user.id
        await self.ensure_user_exists(user_id)

        # Query your 'user_inventory' joined with 'cart_types'
        query = """
        SELECT ct.name, ct.icon_emoji, ui.quantity
        FROM user_inventory ui
        JOIN cart_types ct ON ui.cart_type_id = ct.id
        WHERE ui.user_id = $1 AND ui.quantity > 0
        ORDER BY ct.rarity_level DESC
        """
        
        inventory = await self.bot.db.fetch(query, user_id)

        # Query badges
        badge_query = """
            SELECT si.name, si.value_payload 
            FROM user_item_inventory uii
            JOIN shop_items si ON uii.item_id = si.id
            WHERE uii.user_id = $1 AND si.item_type = 'BADGE'
        """
        badges = await self.bot.db.fetch(badge_query, user_id)

        if not inventory and not badges:
            await interaction.followup.send("You have no carts or badges! Go play some games.")
            return

        # Format the output
        description = ""
        total_carts = 0
        for row in inventory:
            # Using your schema: name, icon_emoji, quantity
            emoji = row['icon_emoji'] if row['icon_emoji'] else "🛒"
            description += f"{emoji} **{row['name']}**: {row['quantity']}\n"
            total_carts += row['quantity']

        embed = discord.Embed(
            title=f"{interaction.user.display_name}'s Garage",
            description=description,
            color=discord.Color.gold()
        )
        embed.set_footer(text=f"Total Carts: {total_carts}")
        
        # Add badges to embed (as thumbnail or fields? Plan says "Add badge images to embed")
        # If value_payload contains an image URL, we can use it.
        # If multiple badges, maybe just list them or use the "highest" one as thumbnail.
        if badges:
            badge_list = []
            for b in badges:
                badge_list.append(b['name'])
                # If we want to show the image, we can set thumbnail to the first badge found
                if not embed.thumbnail.url and b['value_payload'] and b['value_payload'].startswith('http'):
                    embed.set_thumbnail(url=b['value_payload'])
            
            embed.add_field(name="Badges", value=", ".join(badge_list), inline=False)
        
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="cartgift", description="Gift carts to another user")
    @app_commands.describe(
        user="The user to gift to",
        cart_type="The type of cart to gift",
        amount="Amount to gift"
    )
    @app_commands.choices(cart_type=[
        app_commands.Choice(name="Wooden Cart", value=1),
        app_commands.Choice(name="Bronze Cart", value=2),
        app_commands.Choice(name="Silver Cart", value=3)
    ])
    async def cartgift(self, interaction: discord.Interaction, user: discord.User, cart_type: int, amount: int):
        if amount <= 0:
            await interaction.response.send_message("❌ Amount must be positive.", ephemeral=True)
            return
            
        if user.id == interaction.user.id:
            await interaction.response.send_message("❌ You cannot gift yourself.", ephemeral=True)
            return

        await interaction.response.defer()
        
        sender_id = interaction.user.id
        receiver_id = user.id
        
        await self.ensure_user_exists(sender_id)
        await self.ensure_user_exists(receiver_id)

        # Transaction
        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():
                # Check sender balance and lock row
                balance = await conn.fetchval(
                    "SELECT quantity FROM user_inventory WHERE user_id = $1 AND cart_type_id = $2 FOR UPDATE",
                    sender_id, cart_type
                )
                
                if not balance or balance < amount:
                    await interaction.followup.send("❌ You don't have enough carts!", ephemeral=True)
                    return

                # Deduct from sender
                await conn.execute(
                    "UPDATE user_inventory SET quantity = quantity - $1 WHERE user_id = $2 AND cart_type_id = $3",
                    amount, sender_id, cart_type
                )
                
                # Add to receiver
                await conn.execute(
                    """
                    INSERT INTO user_inventory (user_id, cart_type_id, quantity)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (user_id, cart_type_id)
                    DO UPDATE SET quantity = user_inventory.quantity + $3
                    """,
                    receiver_id, cart_type, amount
                )
                
                # Log transaction
                await conn.execute(
                    "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
                    sender_id, 'GIFT_SENT', -amount, cart_type
                )
                await conn.execute(
                    "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
                    receiver_id, 'GIFT_RECEIVED', amount, cart_type
                )

        cart_name = "Wooden Cart"
        if cart_type == 2: cart_name = "Bronze Cart"
        elif cart_type == 3: cart_name = "Silver Cart"

        await interaction.followup.send(f"✅ Successfully gifted {amount} {cart_name} to {user.mention}!")

    @app_commands.command(name="stats", description="View your game stats")
    async def stats(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        await self.ensure_user_exists(user_id)
        
        # Fetch user stats
        user_data = await self.bot.db.fetchrow("SELECT total_wins, joined_at FROM users WHERE discord_id = $1", user_id)
        
        # Fetch total carts
        total_carts = await self.bot.db.fetchval("SELECT SUM(quantity) FROM user_inventory WHERE user_id = $1", user_id)
        
        embed = discord.Embed(title=f"📊 Stats for {interaction.user.display_name}", color=discord.Color.blue())
        embed.add_field(name="Total Wins", value=user_data['total_wins'], inline=True)
        embed.add_field(name="Total Carts", value=total_carts or 0, inline=True)
        embed.add_field(name="Joined At", value=user_data['joined_at'].strftime("%Y-%m-%d"), inline=True)
        
        await interaction.response.send_message(embed=embed)

async def setup(bot):
    await bot.add_cog(Economy(bot))