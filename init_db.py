import asyncio
import os
from dotenv import load_dotenv
from utils.db import Database

load_dotenv()

async def init_db():
    print("Initializing database...")
    
    db = Database()
    await db.create_pool()
    
    try:
        with open('schema.sql', 'r') as f:
            schema = f.read()
            
        await db.execute(schema)
        print("✅ Database schema initialized successfully.")
        
    except Exception as e:
        print(f"❌ Error initializing database: {e}")
    finally:
        if db.pool:
            await db.pool.close()

if __name__ == "__main__":
    asyncio.run(init_db())
