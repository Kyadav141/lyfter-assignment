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
async def test_stats_total_messages(client, monkeypatch):
    """Test total message count in stats."""
    for i in range(3):
        await insert_message(
            client, f"m{i}", "+919876543210", "+14155550100",
            f"2025-01-15T{10+i:02d}:00:00Z", f"Message {i}", monkeypatch
        )
    
    response = await client.get("/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["total_messages"] == 3

@pytest.mark.asyncio
async def test_stats_senders_count(client, monkeypatch):
    """Test unique senders count."""
    await insert_message(
        client, "m1", "+919876543210", "+14155550100",
        "2025-01-15T10:00:00Z", "Message 1", monkeypatch
    )
    await insert_message(
        client, "m2", "+919876543210", "+14155550100",
        "2025-01-15T11:00:00Z", "Message 2", monkeypatch
    )
    await insert_message(
        client, "m3", "+911234567890", "+14155550100",
        "2025-01-15T12:00:00Z", "Message 3", monkeypatch
    )
    
    response = await client.get("/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["senders_count"] == 2

@pytest.mark.asyncio
async def test_stats_messages_per_sender(client, monkeypatch):
    """Test messages per sender breakdown."""
    await insert_message(
        client, "m1", "+919876543210", "+14155550100",
        "2025-01-15T10:00:00Z", "Msg", monkeypatch
    )
    await insert_message(
        client, "m2", "+919876543210", "+14155550100",
        "2025-01-15T11:00:00Z", "Msg", monkeypatch
    )
    await insert_message(
        client, "m3", "+911234567890", "+14155550100",
        "2025-01-15T12:00:00Z", "Msg", monkeypatch
    )
    
    response = await client.get("/stats")
    assert response.status_code == 200
    data = response.json()
    
    senders = {s["from"]: s["count"] for s in data["messages_per_sender"]}
    assert senders["+919876543210"] == 2
    assert senders["+911234567890"] == 1

@pytest.mark.asyncio
async def test_stats_timestamps(client, monkeypatch):
    """Test first and last message timestamps."""
    await insert_message(
        client, "m1", "+919876543210", "+14155550100",
        "2025-01-15T10:00:00Z", "First", monkeypatch
    )
    await insert_message(
        client, "m2", "+919876543210", "+14155550100",
        "2025-01-15T20:00:00Z", "Last", monkeypatch
    )
    
    response = await client.get("/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["first_message_ts"] == "2025-01-15T10:00:00Z"
    assert data["last_message_ts"] == "2025-01-15T20:00:00Z"
