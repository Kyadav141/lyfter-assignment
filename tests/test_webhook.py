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

@pytest.mark.asyncio
async def test_webhook_valid_signature(client, monkeypatch):
    """Test webhook with valid signature."""
    monkeypatch.setenv("WEBHOOK_SECRET", "testsecret")
    
    body_dict = {
        "message_id": "m1",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }
    body = json.dumps(body_dict).encode()
    signature = compute_signature(body, "testsecret")
    
    response = await client.post(
        "/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature": signature
        }
    )
    
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

@pytest.mark.asyncio
async def test_webhook_invalid_signature(client, monkeypatch):
    """Test webhook with invalid signature."""
    monkeypatch.setenv("WEBHOOK_SECRET", "testsecret")
    
    body = json.dumps({
        "message_id": "m1",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }).encode()
    
    response = await client.post(
        "/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature": "invalidsignature"
        }
    )
    
    assert response.status_code == 401
    assert response.json() == {"detail": "invalid signature"}

@pytest.mark.asyncio
async def test_webhook_duplicate_message(client, monkeypatch):
    """Test idempotency with duplicate message_id."""
    monkeypatch.setenv("WEBHOOK_SECRET", "testsecret")
    
    body_dict = {
        "message_id": "m1",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }
    body = json.dumps(body_dict).encode()
    signature = compute_signature(body, "testsecret")
    
    # First request
    response1 = await client.post(
        "/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature": signature
        }
    )
    assert response1.status_code == 200
    
    # Duplicate request
    response2 = await client.post(
        "/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature": signature
        }
    )
    assert response2.status_code == 200
    assert response2.json() == {"status": "ok"}

@pytest.mark.asyncio
async def test_webhook_invalid_e164_format(client, monkeypatch):
    """Test validation of E.164 format."""
    monkeypatch.setenv("WEBHOOK_SECRET", "testsecret")
    
    body_dict = {
        "message_id": "m1",
        "from": "919876543210",  # Missing +
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }
    body = json.dumps(body_dict).encode()
    signature = compute_signature(body, "testsecret")
    
    response = await client.post(
        "/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature": signature
        }
    )
    
    assert response.status_code == 422
