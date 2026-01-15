import pytest
import json
import hmac
import hashlib
from httpx import AsyncClient
from app.main import app
from app.models import init_db, get_connection

@pytest.fixture
async def client():
    """FastAPI test client."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        yield client

@pytest.fixture(autouse=True)
def setup_db():
    """Setup test database."""
    init_db()
    yield
    # Cleanup
    conn = get_connection()
    conn.execute("DELETE FROM messages")
    conn.commit()
    conn.close()

def compute_signature(body: bytes, secret: str) -> str:
    """Compute HMAC-SHA256 signature."""
    return hmac.new(
        secret.encode(),
        body,
        hashlib.sha256
    ).hexdigest()

async def insert_message(client, msg_id, from_num, to_num, ts, text, monkeypatch):
    """Helper to insert a test message."""
    monkeypatch.setenv("WEBHOOK_SECRET", "testsecret")
    
    body_dict = {
        "message_id": msg_id,
        "from": from_num,
        "to": to_num,
        "ts": ts,
        "text": text
    }
    body = json.dumps(body_dict).encode()
    signature = compute_signature(body, "testsecret")
    
    return await client.post(
        "/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature": signature
        }
    )

@pytest.mark.asyncio
async def test_messages_pagination(client, monkeypatch):
    """Test pagination of messages."""
    # Insert 5 messages
    for i in range(5):
        await insert_message(
            client, f"m{i}", "+919876543210", "+14155550100",
            f"2025-01-{10+i:02d}T10:00:00Z", f"Message {i}", monkeypatch
        )
    
    # Test limit and offset
    response = await client.get("/messages?limit=2&offset=0")
    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) == 2
    assert data["total"] == 5
    assert data["limit"] == 2
    assert data["offset"] == 0

@pytest.mark.asyncio
async def test_messages_filter_by_from(client, monkeypatch):
    """Test filtering by from number."""
    await insert_message(
        client, "m1", "+919876543210", "+14155550100",
        "2025-01-15T10:00:00Z", "Hello", monkeypatch
    )
    await insert_message(
        client, "m2", "+911234567890", "+14155550100",
        "2025-01-15T11:00:00Z", "Hi", monkeypatch
    )
    
    response = await client.get("/messages?from=+919876543210")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["data"][0]["from"] == "+919876543210"

@pytest.mark.asyncio
async def test_messages_filter_by_since(client, monkeypatch):
    """Test filtering by since timestamp."""
    await insert_message(
        client, "m1", "+919876543210", "+14155550100",
        "2025-01-15T09:00:00Z", "Early", monkeypatch
    )
    await insert_message(
        client, "m2", "+919876543210", "+14155550100",
        "2025-01-15T11:00:00Z", "Late", monkeypatch
    )
    
    response = await client.get("/messages?since=2025-01-15T10:00:00Z")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["data"][0]["text"] == "Late"

@pytest.mark.asyncio
async def test_messages_filter_by_q(client, monkeypatch):
    """Test free-text search."""
    await insert_message(
        client, "m1", "+919876543210", "+14155550100",
        "2025-01-15T10:00:00Z", "Hello World", monkeypatch
    )
    await insert_message(
        client, "m2", "+919876543210", "+14155550100",
        "2025-01-15T11:00:00Z", "Goodbye", monkeypatch
    )
    
    response = await client.get("/messages?q=Hello")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert "Hello" in data["data"][0]["text"]

@pytest.mark.asyncio
async def test_messages_ordering(client, monkeypatch):
    """Test ordering by ts and message_id."""
    await insert_message(
        client, "m3", "+919876543210", "+14155550100",
        "2025-01-15T10:00:00Z", "C", monkeypatch
    )
    await insert_message(
        client, "m1", "+919876543210", "+14155550100",
        "2025-01-15T10:00:00Z", "A", monkeypatch
    )
    await insert_message(
        client, "m2", "+919876543210", "+14155550100",
        "2025-01-15T10:00:00Z", "B", monkeypatch
    )
    
    response = await client.get("/messages")
    assert response.status_code == 200
    data = response.json()
    assert data["data"][0]["message_id"] == "m1"
    assert data["data"][1]["message_id"] == "m2"
    assert data["data"][2]["message_id"] == "m3"
