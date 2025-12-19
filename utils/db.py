import asyncpg
import os

class Database:
    def __init__(self):
        self.pool = None

    async def create_pool(self):
        # We parse the DATABASE_URL from the environment
        dsn = os.getenv("DATABASE_URL")
        self.pool = await asyncpg.create_pool(dsn)
        print("✅ Database connection established.")

    async def execute(self, query, *args):
        """Wrapper for simple executions without return."""
        async with self.pool.acquire() as connection:
            await connection.execute(query, *args)

    async def fetch(self, query, *args):
        """Wrapper for selecting multiple rows."""
        async with self.pool.acquire() as connection:
            return await connection.fetch(query, *args)

    async def fetchval(self, query, *args):
        """Wrapper for selecting a single value."""
        async with self.pool.acquire() as connection:
            return await connection.fetchval(query, *args)

    async def fetchrow(self, query, *args):
        """Wrapper for selecting a single row."""
        async with self.pool.acquire() as connection:
            return await connection.fetchrow(query, *args)

    async def close(self):
        if self.pool:
            await self.pool.close()
            print("✅ Database connection closed.")
