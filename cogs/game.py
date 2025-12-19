import discord
from discord.ext import commands, tasks
import asyncio
import random
import datetime
from typing import Optional
from PIL import Image, ImageOps
import io

GAME_CHANNEL_ID = 1449588950887825576

class Game(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.game_active = False
        self.game_lock = asyncio.Lock()
        self.correct_answer: Optional[str] = None
        self.user_attempts = {} # user_id -> list of timestamps
        self.current_game_mode = "thrill_coaster"
        self.current_question_id = None
        self.next_question_time = datetime.datetime.now() + datetime.timedelta(minutes=1) # Start questions soon after boot
        self.next_event_time = datetime.datetime.now() + datetime.timedelta(hours=random.uniform(1, 6)) # Start first event in 1-6 hours
        
        # Event mode state
        self.event_active = False
        self.event_end_time: Optional[datetime.datetime] = None
        self.event_mode: Optional[str] = None
        self.event_task: Optional[asyncio.Task] = None
        self.event_stats = {} # user_id -> {'total_carts': int, 'rarities': set(), 'name': str}
        
        # Start the background task
        self.game_loop.start()

    def cog_unload(self):
        self.game_loop.cancel()
        if self.event_task:
            self.event_task.cancel()

    @tasks.loop(minutes=1)
    async def game_loop(self):
        # If an event is running, don't do anything (the event loop handles games)
        if self.event_active:
            return

        now = datetime.datetime.now()

        # Check for Event Trigger
        if now >= self.next_event_time:
            # Start event (Whack-a-Snail or Thrill Coaster for 5-15 mins)
            duration = random.randint(5, 15)
            mode = random.choice(["whack_a_snail", "thrill_coaster"])
            await self.start_continuous_event(mode=mode, duration_minutes=duration)
            
            # Schedule next event
            hours = random.uniform(1, 6)
            self.next_event_time = now + datetime.timedelta(hours=hours)
            print(f"Next event scheduled for: {self.next_event_time}")
            return

        # Check for Random Question Trigger
        if not self.game_active and now >= self.next_question_time:
            await self.start_random_game()
            
            # Schedule next question in 1-6 minutes
            minutes = random.uniform(1, 6)
            self.next_question_time = now + datetime.timedelta(minutes=minutes)
            print(f"Next question scheduled for: {self.next_question_time}")

    @game_loop.before_loop
    async def before_game_loop(self):
        await self.bot.wait_until_ready()
        # Initial delay to avoid instant start on reboot
        await asyncio.sleep(60) 

    async def stop_game(self):
        """
        Force stops the current game and announces it.
        """
        async with self.game_lock:
            if not self.game_active and not self.event_active:
                return
            
            # Cancel event task if running
            if self.event_task and not self.event_task.done():
                self.event_task.cancel()
                self.event_task = None
            
            if self.event_active:
                channel = self.bot.get_channel(GAME_CHANNEL_ID)
                if channel:
                    await self.send_event_recap(channel)

            self.game_active = False
            self.event_active = False
            self.event_end_time = None
            self.event_mode = None
            self.correct_answer = None
            self.user_attempts = {}
            
            channel = self.bot.get_channel(GAME_CHANNEL_ID)
            if channel:
                await channel.send("🛑 **Game Force Stopped by Admin!** 🛑")

    async def start_continuous_event(self, mode: str, duration_minutes: int):
        """
        Starts a continuous event that runs repeatedly for a specified duration.
        Currently supports 'whack_a_snail' and 'chaos_mode'.
        
        Args:
            mode: The game mode to run continuously.
            duration_minutes: How many minutes the event should run.
        """
        if self.game_active or self.event_active:
            return
        
        self.event_active = True
        self.event_mode = mode
        self.event_end_time = datetime.datetime.now() + datetime.timedelta(minutes=duration_minutes)
        self.event_stats = {}
        
        game_channel = self.bot.get_channel(GAME_CHANNEL_ID)
        if game_channel:
            await game_channel.send(f"🎪 **{mode.replace('_', ' ').title()} Event Started!** 🎪\nRuns for {duration_minutes} minutes. Get ready!")
        
        # Start the event loop
        self.event_task = asyncio.create_task(self._continuous_event_loop())

    async def send_event_recap(self, channel):
        if not self.event_stats:
            return

        # Sort by total carts descending
        sorted_stats = sorted(self.event_stats.items(), key=lambda item: item[1]['total_carts'], reverse=True)
        
        embed = discord.Embed(title="🏆 Event Leaderboard 🏆", description="Here are the top performers from this event!", color=discord.Color.gold())
        
        # Top 10
        for i, (user_id, stats) in enumerate(sorted_stats[:10], 1):
            unique_rarities = len(stats['rarities'])
            embed.add_field(
                name=f"#{i} {stats['name']}",
                value=f"🛒 **{stats['total_carts']}** Carts\n💎 **{unique_rarities}** Unique Rarities",
                inline=False
            )
            
        # Find user with most unique rarities
        most_unique = max(self.event_stats.items(), key=lambda item: len(item[1]['rarities']))
        # Only show if they have at least 1 rarity
        if most_unique and len(most_unique[1]['rarities']) > 0:
            user_id, stats = most_unique
            embed.add_field(
                name="🌟 Rarity Hunter",
                value=f"**{stats['name']}** collected **{len(stats['rarities'])}** unique rarities!",
                inline=False
            )

        await channel.send(embed=embed)
    
    async def _continuous_event_loop(self):
        """
        Internal loop that runs game rounds continuously until event ends.
        """
        try:
            while self.event_active and datetime.datetime.now() < self.event_end_time:
                # Start a round
                await self.start_random_game(mode=self.event_mode, is_event_round=True)
                
                # Wait for the round to complete or timeout
                timeout = 0
                max_timeout = 30
                poll_interval = 0.5
                
                if self.event_mode == "chaos_mode":
                    max_timeout = random.uniform(1, 2)
                    poll_interval = 0.1

                while self.game_active and timeout < max_timeout:
                    await asyncio.sleep(poll_interval)
                    timeout += poll_interval
                
                # If game is still active after timeout, force stop this round
                if self.game_active:
                    async with self.game_lock:
                        self.game_active = False
                        game_channel = self.bot.get_channel(GAME_CHANNEL_ID)
                        if game_channel and self.event_mode != "chaos_mode":
                            await game_channel.send("⏱️ Time's up! No one answered correctly.")
                
                # Check if event should continue
                if not self.event_active or datetime.datetime.now() >= self.event_end_time:
                    break
                
                # Wait before next round
                wait_time = 5
                if self.event_mode == "chaos_mode":
                    wait_time = 0
                elif self.event_mode == "thrill_coaster":
                    wait_time = 0  # Immediate next question
                
                await asyncio.sleep(wait_time)
            
            # Event ended
            self.event_active = False
            self.event_end_time = None
            self.event_mode = None
            
            game_channel = self.bot.get_channel(GAME_CHANNEL_ID)
            if game_channel:
                await game_channel.send("🎊 **Event Completed!** 🎊\nThanks for playing!")
                await self.send_event_recap(game_channel)
        
        except asyncio.CancelledError:
            # Event was cancelled
            pass
        except Exception as e:
            print(f"Error in continuous event loop: {e}")
            self.event_active = False

    async def start_random_game(self, mode: Optional[str] = None, is_event_round: bool = False):
        """
        Starts a new game round.
        
        Args:
            mode: Optional game mode override. If None, picks random mode.
            is_event_round: Whether this is part of a continuous event.
        """
        if self.game_active:
            return

        # Pick Game Mode
        if mode:
            self.current_game_mode = mode
        else:
            modes = ["thrill_coaster", "hall_of_mirrors", "whack_a_snail"]
            self.current_game_mode = random.choice(modes)

        # If Thrill Coaster is selected and it's NOT an event round, start it as a continuous event
        if self.current_game_mode == "thrill_coaster" and not is_event_round:
            # Start Thrill Coaster event for 3-5 minutes
            duration = random.randint(3, 5)
            await self.start_continuous_event(mode="thrill_coaster", duration_minutes=duration)
            return

        # 1. Select Rarity & Fetch Question
        # Rarity weights: (rarity_level, weight)
        rarity_weights = [
            (1, 0.55), # Common
            (2, 0.30), # Rare
            (3, 0.15), # Epic
            #(4, 0.04), # Mythic
            #(5, 0.01)  # Legendary
        ]
        
        rarities = [r[0] for r in rarity_weights]
        weights = [r[1] for r in rarity_weights]
        
        # Try to find a question based on rarity
        question = None
        
        # We might need to try multiple times if a rarity has no questions, 
        # but to prevent infinite loops or complex logic, we'll try the selected rarity first,
        # and if that fails, fall back to global random.
        
        selected_rarity = random.choices(rarities, weights=weights, k=1)[0]
        self.current_rarity_level = selected_rarity
        
        # Try to find a question of this rarity not played recently
        # If the mode is thrill_coaster, only use questions categorized as 'real_question'
        # If the mode is chaos_mode, only use questions categorized as 'general'
        if self.current_game_mode == "thrill_coaster":
            category_filter = "AND gq.category = 'real_question'"
        elif self.current_game_mode == "chaos_mode":
            category_filter = "AND gq.category = 'general'"
        else:
            category_filter = ""

        # Updated query to include questions with cart_type_id IS NULL (universal questions)
        # We check question_rarity_map for generic questions to ensure they support the selected rarity
        # If no mapping exists (qrm.message_id IS NULL), we assume it's universal and allows all rarities
        query = f"""
            SELECT gq.* 
            FROM game_questions gq
            LEFT JOIN cart_types ct ON gq.cart_type_id = ct.id
            LEFT JOIN question_rarity_map qrm ON gq.message_id = qrm.message_id
            WHERE (
                ct.rarity_level = $1 
                OR (gq.cart_type_id IS NULL AND (qrm.rarity_level = $1 OR qrm.message_id IS NULL))
            )
              AND (gq.last_played_at IS NULL OR gq.last_played_at < NOW() - INTERVAL '24 hours')
              {category_filter}
            ORDER BY RANDOM() 
            LIMIT 1
        """
        question = await self.bot.db.fetchrow(query, selected_rarity)
        
        # If no fresh question of that rarity, try any question of that rarity
        if not question:
            query = f"""
                SELECT gq.* 
                FROM game_questions gq
                LEFT JOIN cart_types ct ON gq.cart_type_id = ct.id
                LEFT JOIN question_rarity_map qrm ON gq.message_id = qrm.message_id
                WHERE (
                    ct.rarity_level = $1 
                    OR (gq.cart_type_id IS NULL AND (qrm.rarity_level = $1 OR qrm.message_id IS NULL))
                )
                {category_filter}
                ORDER BY RANDOM() 
                LIMIT 1
            """
            question = await self.bot.db.fetchrow(query, selected_rarity)

        # Fallback 1: Any fresh question (ignoring rarity)
        if not question:
            # Fallback: any fresh question (respect category for thrill_coaster and chaos_mode)
            if self.current_game_mode == "thrill_coaster":
                category_where = "AND category = 'real_question'"
            elif self.current_game_mode == "chaos_mode":
                category_where = "AND category = 'general'"
            else:
                category_where = ""

            query = f"""
                SELECT * FROM game_questions 
                WHERE (last_played_at IS NULL OR last_played_at < NOW() - INTERVAL '24 hours')
                {category_where}
                ORDER BY RANDOM() 
                LIMIT 1
            """
            question = await self.bot.db.fetchrow(query)
        
        # Fallback 2: Any question at all
        if not question:
            # Final fallback: any question (respect category for thrill_coaster and chaos_mode)
            if self.current_game_mode == "thrill_coaster":
                query = "SELECT * FROM game_questions WHERE category = 'real_question' ORDER BY RANDOM() LIMIT 1"
            elif self.current_game_mode == "chaos_mode":
                query = "SELECT * FROM game_questions WHERE category = 'general' ORDER BY RANDOM() LIMIT 1"
            else:
                query = "SELECT * FROM game_questions ORDER BY RANDOM() LIMIT 1"
            question = await self.bot.db.fetchrow(query)
            
        if not question:
            print("No questions available to start game.")
            return

        self.current_question_id = question['id']
        self.correct_answer = question['answer']
        self.current_cart_type_id = question.get('cart_type_id')
        
        # Determine/Validate Rarity
        if self.current_cart_type_id:
            # Specific cart question - use its rarity
            cart_info = await self.bot.db.fetchrow("SELECT rarity_level FROM cart_types WHERE id = $1", self.current_cart_type_id)
            if cart_info:
                self.current_rarity_level = cart_info['rarity_level']
        else:
            # Generic question - we need to pick a rarity
            # If we found this question via the first query, self.current_rarity_level is already correct.
            # But if we hit fallback, we need to pick a valid rarity for this question.
            
            # Check allowed rarities for this question
            allowed_rows = await self.bot.db.fetch("SELECT rarity_level FROM question_rarity_map WHERE message_id = $1", question['message_id'])
            allowed_rarities = [r['rarity_level'] for r in allowed_rows]
            
            if allowed_rarities:
                # Filter global weights to only allowed rarities
                valid_r_levels = []
                valid_weights = []
                for r_level, weight in rarity_weights:
                    if r_level in allowed_rarities:
                        valid_r_levels.append(r_level)
                        valid_weights.append(weight)
                
                if valid_r_levels:
                    # Pick based on relative weights
                    self.current_rarity_level = random.choices(valid_r_levels, weights=valid_weights, k=1)[0]
                else:
                    # Should not happen if table is consistent
                    self.current_rarity_level = random.choice(allowed_rarities)
            else:
                # No mapping found? Fallback to global weights (assume universal)
                self.current_rarity_level = random.choices(rarities, weights=weights, k=1)[0]

        # Mode specific adjustments
        if self.current_game_mode == "whack_a_snail":
            self.correct_answer = "cart"
        elif self.current_game_mode == "hall_of_mirrors":
            self.correct_answer = self.correct_answer[::-1]

        # 2. Fetch image
        file = None
        try:
            # If this question doesn't have its own image, pick one that does
            msg_id = question.get('message_id')
            chn_id = question.get('channel_id')

            if not msg_id or not chn_id:
                # Try to find an image from another question matching selected rarity
                image_row = None
                query = f"""
                    SELECT gq.channel_id, gq.message_id
                    FROM game_questions gq
                    LEFT JOIN cart_types ct ON gq.cart_type_id = ct.id
                    LEFT JOIN question_rarity_map qrm ON gq.message_id = qrm.message_id
                    WHERE gq.message_id IS NOT NULL
                      AND (
                          ct.rarity_level = $1 
                          OR (gq.cart_type_id IS NULL AND (qrm.rarity_level = $1 OR qrm.message_id IS NULL))
                      )
                    ORDER BY RANDOM()
                    LIMIT 1
                """
                image_row = await self.bot.db.fetchrow(query, selected_rarity)

                # Fallback: any question with an image
                if not image_row:
                    image_row = await self.bot.db.fetchrow("SELECT channel_id, message_id FROM game_questions WHERE message_id IS NOT NULL ORDER BY RANDOM() LIMIT 1")

                if image_row:
                    chn_id = image_row['channel_id']
                    msg_id = image_row['message_id']
                else:
                    print("No images available to attach to question.")
                    return

            # Now fetch the message
            storage_channel = self.bot.get_channel(chn_id)
            if not storage_channel:
                try:
                    storage_channel = await self.bot.fetch_channel(chn_id)
                except Exception:
                    print(f"Could not find storage channel {chn_id}")
                    return

            storage_message = await storage_channel.fetch_message(msg_id)
            if not storage_message.attachments:
                print("Stored message has no attachments.")
                return

            image_url = storage_message.attachments[0].url

            if self.current_game_mode == "hall_of_mirrors":
                image_data = await storage_message.attachments[0].read()
                with Image.open(io.BytesIO(image_data)) as img:
                    flipped = ImageOps.mirror(img)
                    output = io.BytesIO()
                    flipped.save(output, format="PNG")
                    output.seek(0)
                    file = discord.File(fp=output, filename="mirror.png")
                    image_url = "attachment://mirror.png"

        except Exception as e:
            print(f"Error fetching question image: {e}")
            return

        # 3. Post to Game Channel
        game_channel = self.bot.get_channel(GAME_CHANNEL_ID)
        if not game_channel:
            print(f"Game channel {GAME_CHANNEL_ID} not found.")
            return

        # Fetch reward info
        reward_text = "Random Cart"
        if self.current_cart_type_id:
            cart_info = await self.bot.db.fetchrow("SELECT name, icon_emoji FROM cart_types WHERE id = $1", self.current_cart_type_id)
            if cart_info:
                reward_text = f"{cart_info['icon_emoji']} {cart_info['name']}" if cart_info['icon_emoji'] else cart_info['name']

        title = "🎢 Thrill Coaster!"
        desc = "Type the answer first to win!"
        if self.current_game_mode == "hall_of_mirrors":
            title = "🪞 Hall of Mirrors!"
            desc = "The image is flipped! Type the answer BACKWARDS!"
        elif self.current_game_mode == "whack_a_snail":
            title = "🐌 Whack-a-Snail!"
            desc = "Type 'cart' as fast as you can!"
        elif self.current_game_mode == "chaos_mode":
            title = "🌀 Chaos Mode!"
            desc = "Think fast! The next question is coming in 1-2 seconds!"

        embed = discord.Embed(title=title, description=f"{desc}\n\n**Question:** {question['question']}", color=discord.Color.gold())
        embed.set_image(url=image_url)
        embed.set_footer(text=f"Category: {question['category']} | Difficulty: {question['difficulty_level']} | Reward: {reward_text}")

        if file:
            await game_channel.send(embed=embed, file=file)
        else:
            await game_channel.send(embed=embed)
        
        async with self.game_lock:
            self.game_active = True
            self.user_attempts = {} 

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return
            
        if message.channel.id != GAME_CHANNEL_ID:
            return
            
        if not self.game_active:
            return

        # Spam Protection
        user_id = message.author.id
        now = datetime.datetime.now().timestamp()
        
        if user_id not in self.user_attempts:
            self.user_attempts[user_id] = []
            
        # Clean up old attempts (> 2 seconds ago)
        self.user_attempts[user_id] = [t for t in self.user_attempts[user_id] if now - t < 2.0]
        
        if len(self.user_attempts[user_id]) >= 3:
            # Timeout user (ignore input) - effectively a shadow ban for this attempt
            # Or we could send a message, but that might spam the channel more.
            # Plan says "5s timeout". We can just return.
            return

        self.user_attempts[user_id].append(now)

        # Check Answer
        content = message.content.strip().lower()
        
        if content == self.correct_answer:
            async with self.game_lock:
                if self.game_active: # Double check inside lock
                    self.game_active = False
                    await self.process_winner(message.author, message.channel)

    async def process_winner(self, user, channel):
        """
        Handles the win condition: awards carts and announces winner.
        
        Args:
            user: The Discord user who won.
            channel: The channel to send the announcement to.
        """
        # Award Carts based on mode
        cart_type_id = 1 # Default Wooden
        quantity = 1

        # Determine Cart Type
        if hasattr(self, 'current_cart_type_id') and self.current_cart_type_id:
             cart_type_id = self.current_cart_type_id
        elif hasattr(self, 'current_rarity_level') and self.current_rarity_level:
             # Generic question - pick a cart of the determined rarity
             carts = await self.bot.db.fetch("SELECT id FROM cart_types WHERE rarity_level = $1", self.current_rarity_level)
             if carts:
                 cart_type_id = random.choice(carts)['id']
             else:
                 # Fallback if no carts of that rarity exist
                 cart_type_id = 1
        else:
             # Fallback to random if not set (legacy behavior)
             if self.current_game_mode == "thrill_coaster":
                 cart_type_id = random.randint(1, 3)
             elif self.current_game_mode == "hall_of_mirrors":
                 cart_type_id = random.randint(1, 3)
             elif self.current_game_mode == "whack_a_snail":
                 cart_type_id = 1

        # Determine Quantity based on mode
        if self.current_game_mode == "thrill_coaster":
            quantity = random.randint(1, 3)
        elif self.current_game_mode == "hall_of_mirrors":
            quantity = random.randint(2, 5)
        elif self.current_game_mode == "whack_a_snail":
            quantity = 1
        
        # Check for Cart Magnets
        magnet_count = await self.bot.db.fetchval("""
            SELECT quantity FROM user_item_inventory uii
            JOIN shop_items si ON uii.item_id = si.id
            WHERE uii.user_id = $1 AND si.name = 'Cart Magnet'
        """, user.id) or 0
        
        bonus_msg = ""
        if magnet_count > 0:
            multiplier = 1 + (magnet_count * 0.05)
            new_quantity = int(quantity * multiplier)
            if new_quantity > quantity:
                bonus_msg = f" (Includes +{new_quantity - quantity} from Magnets!)"
                quantity = new_quantity

        await self.award_carts(user.id, cart_type_id, quantity)
        
        # Get cart name and rarity for display and stats
        cart_info = await self.bot.db.fetchrow("SELECT name, rarity_level FROM cart_types WHERE id = $1", cart_type_id)
        cart_name = cart_info['name'] if cart_info else "Unknown Cart"
        rarity_level = cart_info['rarity_level'] if cart_info else 1

        # Track Event Stats
        if self.event_active:
            if user.id not in self.event_stats:
                self.event_stats[user.id] = {
                    "total_carts": 0,
                    "rarities": set(),
                    "name": user.display_name
                }
            self.event_stats[user.id]["total_carts"] += quantity
            self.event_stats[user.id]["rarities"].add(rarity_level)
            # Update name in case it changed
            self.event_stats[user.id]["name"] = user.display_name

        # Update last_played_at
        if self.current_question_id:
            await self.bot.db.execute(
                "UPDATE game_questions SET last_played_at = NOW() WHERE id = $1",
                self.current_question_id
            )

        await channel.send(f"🎉 {user.mention} won! The answer was **{self.correct_answer}**.\nYou won **{quantity}x {cart_name}**!{bonus_msg}")

    async def award_carts(self, user_id, cart_type_id, quantity):
        # Ensure user exists
        await self.bot.db.execute(
            "INSERT INTO users (discord_id) VALUES ($1) ON CONFLICT (discord_id) DO NOTHING",
            user_id
        )
        
        # Update inventory
        query = """
            INSERT INTO user_inventory (user_id, cart_type_id, quantity)
            VALUES ($1, $2, $3)
            ON CONFLICT (user_id, cart_type_id)
            DO UPDATE SET quantity = user_inventory.quantity + $3
        """
        await self.bot.db.execute(query, user_id, cart_type_id, quantity)
        
        # Log transaction
        await self.bot.db.execute(
            "INSERT INTO transaction_logs (user_id, command_name, amount_changed, cart_type_id) VALUES ($1, $2, $3, $4)",
            user_id, 'GAME_WIN', quantity, cart_type_id
        )

async def setup(bot):
    await bot.add_cog(Game(bot))
