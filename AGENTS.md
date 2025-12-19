# CartBot Codebase Structure

## Root Level

-   `main.py` - Discord bot entry point with `AbusementBot` class. Initializes intents, loads cogs, syncs slash commands, and handles global errors.
-   `init_db.py` - Database initialization script.
-   `schema.sql` - SQL schema defining tables (`users`, `cart_types`, `user_inventory`, `game_questions`, `shop_items`, `user_item_inventory`, `transaction_logs`, `config`, `nickname_effects`) and seed data.
-   `overview.md` - Project documentation.
-   `requirements.txt` - Python dependencies.
-   `IMPLEMENTATION_PLAN.md` - Detailed implementation plan.

## Directory: `cogs/`

-   `admin.py` - Admin commands (`/add_question`, `/list_questions`, `/remove_question`, `/start_event`, `/force_stop`, `/reset`).
-   `economy.py` - Economy commands (`/carts`, `/cartgift`, `/stats`). Handles user inventory and transfers.
-   `gambling.py` - Gambling games (`/cartgamble roulette`, `/cartgamble shellgame`, `/cartgamble crash`). Includes cooldowns and transaction logging.
-   `game.py` - Core game loop (`Game` cog). Handles random game triggering, game modes (Thrill Coaster, Hall of Mirrors, Whack-a-Snail), answer checking, and awarding carts (with magnet bonus).
-   `shop.py` - Shop system (`/cartshop`). Handles item purchasing, effects (Role, Consumable, Badge), and nickname management (Name Tag of Shame).

## Directory: `utils/`

-   `db.py` - Database utility module with `Database` class. Handles PostgreSQL connection pooling and query execution methods (`execute`, `fetch`, `fetchval`, `fetchrow`).
