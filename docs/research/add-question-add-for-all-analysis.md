## Analysis: Adding Questions with "Add for All" Logic

### Overview

When adding a question via the /add_question command in admin.py, the 'add_for_all' parameter allows adding the question for all cart types instead of a specific one, resulting in multiple database entries in the game_questions table with the same message_id and channel_id (derived from image upload or image_ref). This message_id serves as the reference to a Discord message containing the image attachment, which is fetched and displayed during gameplay in game.py. The logic ensures the same image is used across all cart types for that question, with no additional handling required elsewhere in the bot.

### Entry Points

-   [cogs/admin.py](cogs/admin.py#L120) - /add_question slash command definition
-   [cogs/game.py](cogs/game.py#L45) - select_question method for retrieving questions during game start

### Core Implementation

#### 1. Question Addition with add_for_all ([cogs/admin.py](cogs/admin.py#L120-L165))

-   The command accepts parameters including question, answer, difficulty_level, category, cart_type (optional), image (file upload), image_ref (string), and add_for_all (boolean, default False).
-   If add_for_all is True, it queries all cart_type_ids from the cart_types table; otherwise, it matches the provided cart_type string to an ID.
-   Image handling processes either an uploaded image (reposted to storage channel, capturing new message_id) or image_ref (parsed as Discord message link/ID, fetching and validating the existing message for image attachment, using its message_id).
-   For each cart_type_id in the list, it inserts a row into game_questions with the same message_id, channel_id, question, answer, difficulty_level, category, and cart_type_id.
-   Success confirmation lists the inserted question IDs.

#### 2. Database Storage ([schema.sql](schema.sql#L26-L34))

-   The game_questions table stores message_id (BIGINT NOT NULL) and channel_id (BIGINT NOT NULL), which hold Discord snowflake IDs referencing the message with the image attachment.
-   Each insert for add_for_all creates a separate row per cart_type_id, all sharing the same message_id and channel_id.
-   No image_ref column exists; message_id effectively acts as the image reference.

#### 3. Question Retrieval and Image Usage ([cogs/game.py](cogs/game.py#L45-L85))

-   select_question randomly selects a question row from game_questions based on cart rarity, preferring unplayed questions, with fallbacks to ensure selection.
-   The retrieved row's message_id and channel_id are used to fetch the Discord message from the storage channel.
-   The message's first attachment is assumed to be an image; its URL is extracted for embedding in the game.
-   For hall_of_mirrors mode, the image is downloaded, flipped horizontally using PIL, and re-uploaded as a new file attachment.
-   If message fetch fails or no attachment exists, the game aborts with error logging.

### Data Flow

1. User invokes /add_question with add_for_all=True, providing image or image_ref ([cogs/admin.py](cogs/admin.py#L120)).
2. Image is processed to obtain final_message_id and final_channel_id ([cogs/admin.py](cogs/admin.py#L46-L63)).
3. For each cart_type_id, a row is inserted into game_questions with the shared message_id and channel_id ([cogs/admin.py](cogs/admin.py#L150-L160)).
4. During game start, select_question retrieves a question row including message_id and channel_id ([cogs/game.py](cogs/game.py#L45)).
5. The message is fetched using channel_id and message_id, and the image URL is extracted for display ([cogs/game.py](cogs/game.py#L86-L105)).
6. The image is embedded in the game message, with mode-specific modifications if applicable ([cogs/game.py](cogs/game.py#L106-L125)).

### Key Patterns

-   **Shared Image Reference**: Multiple game_questions rows reference the same Discord message via identical message_id and channel_id, ensuring consistent image usage across cart types.
-   **Fallback Selection**: Question retrieval uses weighted rarity selection with recency checks to avoid repetition, but does not differentiate based on shared message_id.
-   **Attachment Assumption**: Code assumes the referenced message has exactly one image attachment; no validation beyond fetch success.

### Configuration

-   Storage channel ID is retrieved from config table for image reposting ([cogs/admin.py](cogs/admin.py#L50)).
-   Rarity weights for question selection are hardcoded (55% common, 30% rare, 15% epic) ([cogs/game.py](cogs/game.py#L47)).
-   Recency threshold is fixed at 24 hours for last_played_at checks ([cogs/game.py](cogs/game.py#L55)).

### Error Handling

-   Add question fails if no image or invalid image_ref ([cogs/admin.py](cogs/admin.py#L38)).
-   Image upload fails if attachment is not an image or storage channel not found ([cogs/admin.py](cogs/admin.py#L46-L63)).
-   Game start aborts if message fetch fails or no attachment ([cogs/game.py](cogs/game.py#L86-L105)).
-   Question selection logs "No questions available" if table is empty ([cogs/game.py](cogs/game.py#L85)).
