import sqlite3
from typing import Optional
from app.config import config

def get_connection() -> sqlite3.Connection:
    """Get a database connection."""
    # Extract the path from DATABASE_URL (sqlite:////data/app.db -> /data/app.db)
    db_url = config.DATABASE_URL
    if db_url.startswith("sqlite:///"):
        db_path = db_url[10:]  # Remove 'sqlite:///'
    else:
        db_path = db_url.replace("sqlite:///", "")
    
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn

def init_db() -> None:
    """Initialize the database schema."""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            message_id TEXT PRIMARY KEY,
            from_msisdn TEXT NOT NULL,
            to_msisdn TEXT NOT NULL,
            ts TEXT NOT NULL,
            text TEXT,
            created_at TEXT NOT NULL
        )
    """)
    
    conn.commit()
    conn.close()

def is_db_ready() -> bool:
    """Check if database is ready and accessible."""
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        conn.close()
        return True
    except Exception:
        return False
