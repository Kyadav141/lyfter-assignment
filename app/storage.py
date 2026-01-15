import sqlite3
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
from app.models import get_connection

class Storage:
    """Database operations."""
    
    @staticmethod
    def insert_message(
        message_id: str,
        from_msisdn: str,
        to_msisdn: str,
        ts: str,
        text: Optional[str] = None
    ) -> tuple[bool, bool]:  # (success, is_duplicate)
        """
        Insert a message. Returns (success, is_duplicate).
        Idempotent: returns True for duplicate with same message_id.
        """
        conn = get_connection()
        cursor = conn.cursor()
        
        try:
            created_at = datetime.now(timezone.utc).isoformat()
            cursor.execute("""
                INSERT INTO messages (message_id, from_msisdn, to_msisdn, ts, text, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (message_id, from_msisdn, to_msisdn, ts, text, created_at))
            conn.commit()
            return True, False
        except sqlite3.IntegrityError:
            # Duplicate message_id
            return True, True
        finally:
            conn.close()
    
    @staticmethod
    def get_messages(
        limit: int = 50,
        offset: int = 0,
        from_msisdn: Optional[str] = None,
        since: Optional[str] = None,
        q: Optional[str] = None
    ) -> tuple[List[Dict[str, Any]], int]:
        """
        Retrieve messages with pagination and filters.
        Returns (messages, total_count).
        """
        conn = get_connection()
        cursor = conn.cursor()
        
        # Build query
        where_clauses = []
        params = []
        
        if from_msisdn:
            where_clauses.append("from_msisdn = ?")
            params.append(from_msisdn)
        
        if since:
            where_clauses.append("ts >= ?")
            params.append(since)
        
        if q:
            where_clauses.append("text LIKE ?")
            params.append(f"%{q}%")
        
        where_clause = " AND ".join(where_clauses) if where_clauses else "1=1"
        
        # Get total count
        count_query = f"SELECT COUNT(*) as count FROM messages WHERE {where_clause}"
        cursor.execute(count_query, params)
        total = cursor.fetchone()["count"]
        
        # Get paginated results
        query = f"""
            SELECT message_id, from_msisdn, to_msisdn, ts, text
            FROM messages
            WHERE {where_clause}
            ORDER BY ts ASC, message_id ASC
            LIMIT ? OFFSET ?
        """
        cursor.execute(query, params + [limit, offset])
        messages = [dict(row) for row in cursor.fetchall()]
        
        conn.close()
        return messages, total
    
    @staticmethod
    def get_stats() -> Dict[str, Any]:
        """Get message statistics."""
        conn = get_connection()
        cursor = conn.cursor()
        
        # Total messages
        cursor.execute("SELECT COUNT(*) as count FROM messages")
        total_messages = cursor.fetchone()["count"]
        
        # Unique senders
        cursor.execute("SELECT COUNT(DISTINCT from_msisdn) as count FROM messages")
        senders_count = cursor.fetchone()["count"]
        
        # Messages per sender (top 10)
        cursor.execute("""
            SELECT from_msisdn, COUNT(*) as count
            FROM messages
            GROUP BY from_msisdn
            ORDER BY count DESC
            LIMIT 10
        """)
        messages_per_sender = [
            {"from": row["from_msisdn"], "count": row["count"]}
            for row in cursor.fetchall()
        ]
        
        # First and last message timestamps
        cursor.execute("""
            SELECT MIN(ts) as first_ts, MAX(ts) as last_ts FROM messages
        """)
        timestamps = cursor.fetchone()
        first_message_ts = timestamps["first_ts"]
        last_message_ts = timestamps["last_ts"]
        
        conn.close()
        
        return {
            "total_messages": total_messages,
            "senders_count": senders_count,
            "messages_per_sender": messages_per_sender,
            "first_message_ts": first_message_ts,
            "last_message_ts": last_message_ts
        }
