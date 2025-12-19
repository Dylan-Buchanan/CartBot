-- 1. USERS TABLE
CREATE TABLE IF NOT EXISTS users (
    discord_id BIGINT PRIMARY KEY,
    joined_at TIMESTAMPTZ DEFAULT NOW(),
    total_wins INT DEFAULT 0,
    is_banned BOOLEAN DEFAULT FALSE
);

-- 2. CART TYPES
CREATE TABLE IF NOT EXISTS cart_types (
    id SERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    rarity_level INT DEFAULT 1, -- 1=Common, 5=Legendary
    base_value INT DEFAULT 10,  -- Used for gambling/exchange rates
    icon_emoji TEXT             -- Store the discord emoji string here
);

-- 3. USER INVENTORY
CREATE TABLE IF NOT EXISTS user_inventory (
    user_id BIGINT REFERENCES users(discord_id) ON DELETE CASCADE,
    cart_type_id INT REFERENCES cart_types(id) ON DELETE CASCADE,
    quantity INT NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, cart_type_id),
    CONSTRAINT no_negative_carts CHECK (quantity >= 0)
);

-- 4. GAME QUESTIONS
CREATE TABLE IF NOT EXISTS game_questions (
    id SERIAL PRIMARY KEY,
    message_id BIGINT,
    channel_id BIGINT,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    difficulty_level INT DEFAULT 1,
    category TEXT DEFAULT 'general',
    cart_type_id INT REFERENCES cart_types(id),
    last_played_at TIMESTAMPTZ
);

-- 5. SHOP ITEMS
CREATE TABLE IF NOT EXISTS shop_items (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    cost_cart_type_id INT REFERENCES cart_types(id),
    cost_amount INT NOT NULL,
    item_type TEXT NOT NULL, -- 'ROLE', 'CONSUMABLE', 'BADGE'
    value_payload TEXT       -- e.g., Role ID
);

-- 6. USER ITEM INVENTORY
CREATE TABLE IF NOT EXISTS user_item_inventory (
    id SERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(discord_id) ON DELETE CASCADE,
    item_id BIGINT REFERENCES shop_items(id),
    quantity INT DEFAULT 1
);

-- 7. TRANSACTION LOG
CREATE TABLE IF NOT EXISTS transaction_logs (
    id SERIAL PRIMARY KEY,
    user_id BIGINT,
    command_name TEXT,
    amount_changed INT,
    cart_type_id INT,
    timestamp TIMESTAMPTZ DEFAULT NOW()
);

-- 8. CONFIGURATION
CREATE TABLE IF NOT EXISTS config (
    key TEXT PRIMARY KEY,
    value TEXT
);

-- SEED DATA
INSERT INTO cart_types (name, rarity_level, base_value) VALUES
('Wooden Cart', 1, 10),
('Bronze Cart', 2, 50),
('Silver Cart', 3, 500)
ON CONFLICT (name) DO NOTHING;

-- 9. NICKNAME EFFECTS
CREATE TABLE IF NOT EXISTS nickname_effects (
    user_id BIGINT,
    guild_id BIGINT,
    original_nickname TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (user_id, guild_id)
);

-- 10. QUESTION RARITY MAP
CREATE TABLE IF NOT EXISTS question_rarity_map (
    message_id BIGINT,
    rarity_level INT,
    PRIMARY KEY (message_id, rarity_level)
);

-- Ensure unique names for shop items to allow safe seeding
CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_items_name ON shop_items(name);

-- SEED SHOP ITEMS
INSERT INTO shop_items (name, description, cost_cart_type_id, cost_amount, item_type, value_payload) VALUES
('Name Tag of Shame', 'Change a user''s nickname to ''Slow Snail'' for 24h', 1, 40, 'CONSUMABLE', NULL),
('Cart Magnet', '+5% chance to win gambling', 1, 10, 'PERMANENT', NULL),
('Abusement Park Tycoon', 'Special Role', 1, 1000, 'ROLE', 'ROLE_ID_HERE'),
('Speed Enthusiast Badge', 'Show off in /carts', 1, 50, 'BADGE', 'https://example.com/badge1.png'),
('Cart Lover Badge', 'Show off in /carts', 1, 125, 'BADGE', 'https://example.com/badge2.png'),
('Lord of Carts Badge', 'Show off in /carts', 1, 500, 'BADGE', 'https://example.com/badge3.png')
ON CONFLICT (name) DO NOTHING;
