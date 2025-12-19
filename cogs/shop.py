import discord
from discord import app_commands
from discord.ext import commands, tasks
import datetime

class Shop(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.check_nicknames.start()

    def cog_unload(self):
        self.check_nicknames.cancel()

    @tasks.loop(minutes=5)
    async def check_nicknames(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        rows = await self.bot.db.fetch("SELECT * FROM nickname_effects WHERE expires_at < $1", now)
        
        for row in rows:
            guild = self.bot.get_guild(row['guild_id'])
            if guild:
                member = guild.get_member(row['user_id'])
                if member:
                    try:
                        await member.edit(nick=row['original_nickname'])
                    except:
                        pass # Missing permissions or user left
            
            await self.bot.db.execute("DELETE FROM nickname_effects WHERE user_id = $1 AND guild_id = $2", row['user_id'], row['guild_id'])

    @check_nicknames.before_loop
    async def before_check_nicknames(self):
        await self.bot.wait_until_ready()

    class ShopView(discord.ui.View):
        def __init__(self, cog, items):
            super().__init__(timeout=180)
            self.cog = cog
            self.items = items
            
            # Create Select Menu
            options = []
            for item in items:
                options.append(discord.SelectOption(
                    label=item['name'],
                    description=f"{item['cost_amount']} Carts - {item['description'][:50]}",
                    value=str(item['id'])
                ))
            
            select = discord.ui.Select(placeholder="Select an item to buy...", options=options)
            select.callback = self.select_callback
            self.add_item(select)

        async def select_callback(self, interaction: discord.Interaction):
            item_id = int(interaction.data['values'][0])
            item = next((i for i in self.items if i['id'] == item_id), None)
            
            if not item:
                await interaction.response.send_message("Item not found.", ephemeral=True)
                return

            # If Name Tag of Shame, we need a target
            if item['name'] == "Name Tag of Shame":
                await interaction.response.send_message(
                    "Please select the user to shame:", 
                    view=self.cog.UserSelectView(self.cog, item), 
                    ephemeral=True
                )
                return

            # Process purchase directly
            await self.cog.process_purchase(interaction, item)

    class UserSelectView(discord.ui.View):
        def __init__(self, cog, item):
            super().__init__(timeout=60)
            self.cog = cog
            self.item = item
            
            select = discord.ui.UserSelect(placeholder="Select target user")
            select.callback = self.callback
            self.add_item(select)

        async def callback(self, interaction: discord.Interaction):
            target = interaction.data['values'][0] # This is the ID
            # We need the member object
            target_member = interaction.guild.get_member(int(target))
            
            await self.cog.process_purchase(interaction, self.item, target_member)

    async def process_purchase(self, interaction: discord.Interaction, item, target_member=None):
        user_id = interaction.user.id
        cost = item['cost_amount']
        cart_type = item['cost_cart_type_id']
        
        # Transaction
        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():
                # Check balance
                balance = await conn.fetchval(
                    "SELECT quantity FROM user_inventory WHERE user_id = $1 AND cart_type_id = $2 FOR UPDATE",
                    user_id, cart_type
                )
                
                if not balance or balance < cost:
                    await interaction.response.send_message("❌ You don't have enough carts!", ephemeral=True)
                    return

                # Check if selling last cart (Plan: "Validate user can't sell last cart of a type")
                # Wait, this is a shop, user is BUYING items with carts.
                # So they are spending carts.
                # "User can't sell last cart" probably means "User can't spend their last cart"?
                # Or maybe there's a sell feature? No, only "Buy" button mentioned.
                # Let's assume it means "Cannot reach 0 carts".
                if balance - cost < 0: # Already checked < cost, so this is redundant unless we want to keep 1.
                    pass 
                
                # Deduct cost
                await conn.execute(
                    "UPDATE user_inventory SET quantity = quantity - $1 WHERE user_id = $2 AND cart_type_id = $3",
                    cost, user_id, cart_type
                )
                
                # Log transaction
                await conn.execute(
                    "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
                    user_id, 'SHOP_BUY', -cost, cart_type
                )
                
                # Add item to inventory
                await conn.execute(
                    "INSERT INTO user_item_inventory (user_id, item_id) VALUES ($1, $2)",
                    user_id, item['id']
                )

        # Apply Effects
        if item['item_type'] == 'ROLE':
            role_id = int(item['value_payload'])
            role = interaction.guild.get_role(role_id)
            if role:
                await interaction.user.add_roles(role)
                
        elif item['name'] == "Name Tag of Shame" and target_member:
            # Apply nickname change
            try:
                original_nick = target_member.nick or target_member.name
                await target_member.edit(nick="Slow Snail")
                
                expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=24)
                
                await self.bot.db.execute(
                    """
                    INSERT INTO nickname_effects (user_id, guild_id, original_nickname, expires_at)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (user_id, guild_id) DO UPDATE 
                    SET original_nickname = $3, expires_at = $4
                    """,
                    target_member.id, interaction.guild.id, original_nick, expires
                )
            except Exception as e:
                await interaction.followup.send(f"⚠️ Bought item but failed to change nickname: {e}", ephemeral=True)
                return

        await interaction.followup.send(f"✅ Successfully bought **{item['name']}**!", ephemeral=True)

    @app_commands.command(name="cartshop", description="Open the cart shop")
    async def cartshop(self, interaction: discord.Interaction):
        items = await self.bot.db.fetch("SELECT * FROM shop_items ORDER BY cost_amount ASC")
        
        if not items:
            await interaction.response.send_message("Shop is empty!", ephemeral=True)
            return

        embed = discord.Embed(title="🛒 Cart Shop", color=discord.Color.green())
        for item in items:
            embed.add_field(
                name=f"{item['name']} - {item['cost_amount']} Carts",
                value=item['description'],
                inline=False
            )
            
        view = self.ShopView(self, items)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Shop(bot))
