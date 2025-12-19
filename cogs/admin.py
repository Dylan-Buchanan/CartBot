import discord
from discord import app_commands
from discord.ext import commands
import re

QUESTION_STORAGE_CHANNEL_ID = 1449600227169407007 

class Admin(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="add_question", description="Add a new question to the game")
    @app_commands.describe(
        question="The question text to ask",
        answer="The correct answer",
        image="The image for the question (upload new)",
        image_ref="Link or ID of an existing message with an image",
        difficulty="Difficulty level (1-5)",
        category="Question category",
        cart_type="The name of the cart to reward (e.g. 'Wooden Cart')",
        add_for_all="Add this question for ALL cart types (ignores cart_type)"
    )
    @app_commands.default_permissions(administrator=True)
    async def add_question(
        self, 
        interaction: discord.Interaction, 
        question: str,
        answer: str, 
        image: discord.Attachment = None, 
        image_ref: str = None,
        difficulty: int = 1, 
        category: str = "general",
        cart_type: str = None,
        add_for_all: bool = False
    ):
        await interaction.response.defer(ephemeral=True)

        # Allow image_ref to be used for multiple IDs when add_for_all is True
        # Also check if user put IDs in cart_type as a fallback
        effective_image_ref = image_ref
        
        if add_for_all and not image and not image_ref and cart_type:
            # Check if cart_type looks like a list of IDs
            if re.match(r'^[\d,\s]+$', cart_type):
                effective_image_ref = cart_type

        # If not add_for_all, require an image or image_ref
        if not add_for_all and not image and not effective_image_ref:
            await interaction.followup.send("❌ You must provide either an image or an image reference (or a list of message IDs in image_ref).", ephemeral=True)
            return

        final_message_id = None
        final_channel_id = None
        multi_message_ids = []

        try:
            if effective_image_ref:
                # Check for multiple IDs if add_for_all is True
                if add_for_all and ',' in effective_image_ref:
                    try:
                        multi_message_ids = [int(id_str.strip()) for id_str in effective_image_ref.split(',')]
                        final_channel_id = interaction.channel_id
                    except ValueError:
                        await interaction.followup.send("❌ Invalid format for multiple message IDs. Use comma-separated integers.", ephemeral=True)
                        return
                else:
                    # Parse image_ref
                    # Try to parse as URL
                    # https://discord.com/channels/{guild_id}/{channel_id}/{message_id}
                    message_link_pattern = re.compile(r'https://discord\.com/channels/(\d+)/(\d+)/(\d+)')
                    match = message_link_pattern.match(effective_image_ref)
                    
                    target_channel_id = None
                    target_message_id = None

                    if match:
                        _, channel_id, message_id = match.groups()
                        target_channel_id = int(channel_id)
                        target_message_id = int(message_id)
                    else:
                        # Try to parse as message ID (int)
                        try:
                            target_message_id = int(effective_image_ref)
                            target_channel_id = interaction.channel_id # Assume current channel
                        except ValueError:
                            await interaction.followup.send("❌ Invalid image reference. Provide a message link or ID.", ephemeral=True)
                            return

                    # Fetch message
                    try:
                        channel = self.bot.get_channel(target_channel_id)
                        if not channel:
                            channel = await self.bot.fetch_channel(target_channel_id)
                        
                        message = await channel.fetch_message(target_message_id)
                    except discord.NotFound:
                        await interaction.followup.send("❌ Message or channel not found.", ephemeral=True)
                        return
                    except discord.Forbidden:
                        await interaction.followup.send("❌ I don't have permission to access that message/channel.", ephemeral=True)
                        return
                    except Exception as e:
                        await interaction.followup.send(f"❌ Error fetching message: {e}", ephemeral=True)
                        return

                    if not message.attachments or not message.attachments[0].content_type.startswith('image/'):
                        await interaction.followup.send("❌ Referenced message does not have a valid image attachment.", ephemeral=True)
                        return
                    
                    final_message_id = message.id
                    final_channel_id = message.channel.id

            elif image:
                if not image.content_type.startswith('image/'):
                    await interaction.followup.send("❌ Please upload a valid image file.", ephemeral=True)
                    return

                storage_channel = self.bot.get_channel(QUESTION_STORAGE_CHANNEL_ID)
                if not storage_channel:
                    await interaction.followup.send(f"❌ Storage channel not found (ID: {QUESTION_STORAGE_CHANNEL_ID}). Please configure it.", ephemeral=True)
                    return

                # Repost image to storage channel to get a permanent link/reference
                file = await image.to_file()
                storage_message = await storage_channel.send(content=f"Question: {question} | Answer: {answer} (Diff: {difficulty}, Cat: {category})", file=file)
                
                final_message_id = storage_message.id
                final_channel_id = storage_message.channel.id

            # Validate and normalize inputs
            question_text = question.strip()
            if not question_text:
                await interaction.followup.send("❌ Question text cannot be empty.", ephemeral=True)
                return

            normalized_answer = answer.strip().lower()

            # Resolve Cart Types
            cart_type_ids = []
            
            if add_for_all:
                # Use None to indicate "All Cart Types"
                cart_type_ids = [None]
            elif cart_type:
                # Try exact match first
                cart_type_id = await self.bot.db.fetchval("SELECT id FROM cart_types WHERE LOWER(name) = LOWER($1)", cart_type)
                if not cart_type_id:
                    # Try partial match
                    cart_type_id = await self.bot.db.fetchval("SELECT id FROM cart_types WHERE LOWER(name) LIKE LOWER($1)", f"%{cart_type}%")
                
                if not cart_type_id:
                    await interaction.followup.send(f"❌ Cart type '{cart_type}' not found.", ephemeral=True)
                    return
                cart_type_ids = [cart_type_id]
            else:
                cart_type_ids = [None]

            # Prepare items to insert
            items_to_insert = [] # List of (cart_type_id, message_id, channel_id)

            if add_for_all:
                if multi_message_ids:
                    # If multiple IDs provided for "all", create multiple universal questions
                    for msg_id in multi_message_ids:
                        items_to_insert.append((None, msg_id, final_channel_id))
                else:
                    # Single universal question
                    items_to_insert.append((None, final_message_id, final_channel_id))
            else:
                # Specific cart type (or None if not specified and not add_for_all - though that defaults to None anyway)
                c_id = cart_type_ids[0]
                if multi_message_ids:
                    if len(multi_message_ids) != 1:
                        await interaction.followup.send(f"❌ Multiple message IDs provided but only one cart type selected.", ephemeral=True)
                        return
                    items_to_insert.append((c_id, multi_message_ids[0], final_channel_id))
                else:
                    items_to_insert.append((c_id, final_message_id, final_channel_id))

            # Store in DB
            query = """
                INSERT INTO game_questions (message_id, channel_id, question, answer, difficulty_level, category, cart_type_id)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                RETURNING id
            """
            
            inserted_ids = []
            for c_id, msg_id, chn_id in items_to_insert:
                q_id = await self.bot.db.fetchval(
                    query, 
                    msg_id, 
                    chn_id, 
                    question_text,
                    normalized_answer, 
                    difficulty, 
                    category,
                    c_id
                )
                inserted_ids.append(q_id)

            if len(inserted_ids) == 1:
                await interaction.followup.send(f"✅ Question added! ID: {inserted_ids[0]}", ephemeral=True)
            else:
                await interaction.followup.send(f"✅ Added {len(inserted_ids)} questions for all cart types!", ephemeral=True)

        except Exception as e:
            await interaction.followup.send(f"❌ Error adding question: {e}", ephemeral=True)

    @app_commands.command(name="list_questions", description="List all game questions")
    @app_commands.describe(page="Page number")
    @app_commands.default_permissions(administrator=True)
    async def list_questions(self, interaction: discord.Interaction, page: int = 1):
        if page < 1:
            page = 1
        
        limit = 10
        offset = (page - 1) * limit

        query = """
            SELECT id, question, answer, difficulty_level, category, last_played_at 
            FROM game_questions 
            ORDER BY id 
            LIMIT $1 OFFSET $2
        """
        questions = await self.bot.db.fetch(query, limit, offset)

        if not questions:
            await interaction.response.send_message("No questions found on this page.", ephemeral=True)
            return

        embed = discord.Embed(title=f"Game Questions (Page {page})", color=discord.Color.blue())
        
        for q in questions:
            last_played = q['last_played_at'].strftime("%Y-%m-%d %H:%M") if q['last_played_at'] else "Never"
            embed.add_field(
                name=f"ID: {q['id']} | {q['category']} (Diff: {q['difficulty_level']})",
                value=f"Q: {q['question']}\nAnswer: ||{q['answer']}|| | Last Played: {last_played}",
                inline=False
            )

        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="remove_question", description="Remove a question by ID")
    @app_commands.describe(question_id="The ID of the question to remove")
    @app_commands.default_permissions(administrator=True)
    async def remove_question(self, interaction: discord.Interaction, question_id: int):
        query = "DELETE FROM game_questions WHERE id = $1 RETURNING id"
        deleted_id = await self.bot.db.fetchval(query, question_id)

        if deleted_id:
            await interaction.response.send_message(f"✅ Question {deleted_id} removed.", ephemeral=True)
        else:
            await interaction.response.send_message(f"❌ Question {question_id} not found.", ephemeral=True)

    @app_commands.command(name="start_event", description="Force start a game event")
    @app_commands.describe(
        mode="The game mode to start",
        duration_minutes="Duration in minutes (only for Whack-a-Snail, default: 5)"
    )
    @app_commands.choices(mode=[
        app_commands.Choice(name="Thrill Coaster", value="thrill_coaster"),
        app_commands.Choice(name="Hall of Mirrors", value="hall_of_mirrors"),
        app_commands.Choice(name="Whack-a-Snail", value="whack_a_snail"),
        app_commands.Choice(name="Chaos Mode", value="chaos_mode")
    ])
    @app_commands.default_permissions(administrator=True)
    async def start_event(self, interaction: discord.Interaction, mode: str, duration_minutes: int = 5):
        game_cog = self.bot.get_cog("Game")
        if not game_cog:
            await interaction.response.send_message("❌ Game cog not loaded.", ephemeral=True)
            return

        if game_cog.game_active or game_cog.event_active:
            await interaction.response.send_message("❌ A game or event is already active.", ephemeral=True)
            return
        
        # Validate duration
        if duration_minutes < 1 or duration_minutes > 120:
            await interaction.response.send_message("❌ Duration must be between 1 and 120 minutes.", ephemeral=True)
            return

        # For Whack-a-Snail, Chaos Mode, and Thrill Coaster, use continuous event mode
        if mode in ["whack_a_snail", "chaos_mode", "thrill_coaster"]:
            await interaction.response.send_message(f"✅ Starting {duration_minutes}-minute {mode.replace('_', ' ').title()} event!", ephemeral=True)
            await game_cog.start_continuous_event(mode=mode, duration_minutes=duration_minutes)
        else:
            # Other modes run as single games (original behavior)
            await interaction.response.send_message(f"✅ Starting {mode} event!", ephemeral=True)
            await game_cog.start_random_game(mode=mode)

    @app_commands.command(name="force_stop", description="Force stop the current game")
    @app_commands.default_permissions(administrator=True)
    async def force_stop(self, interaction: discord.Interaction):
        game_cog = self.bot.get_cog("Game")
        if not game_cog:
            await interaction.response.send_message("❌ Game cog not loaded.", ephemeral=True)
            return

        if not game_cog.game_active:
            await interaction.response.send_message("❌ No game is currently active.", ephemeral=True)
            return

        await game_cog.stop_game()
        
        await interaction.response.send_message("✅ Game force stopped.", ephemeral=True)

    @app_commands.command(name="reset", description="Reset game state and question timers")
    @app_commands.default_permissions(administrator=True)
    async def reset(self, interaction: discord.Interaction):
        game_cog = self.bot.get_cog("Game")
        if game_cog:
            async with game_cog.game_lock:
                game_cog.game_active = False
                game_cog.user_attempts = {}

        # Reset last_played_at
        await self.bot.db.execute("UPDATE game_questions SET last_played_at = NULL")
        
        await interaction.response.send_message("✅ Game state and question timers reset.", ephemeral=True)

async def setup(bot):
    await bot.add_cog(Admin(bot))
