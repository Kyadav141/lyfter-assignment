from fastapi import FastAPI, Request, HTTPException, Query, status
from fastapi.responses import JSONResponse, PlainTextResponse
import hmac
import hashlib
import time
from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel, Field, validator
import re

from app.config import config, Config
from app.logging_utils import setup_logger, generate_request_id
from app.models import init_db, is_db_ready
from app.storage import Storage
from app.metrics import metrics

# Initialize logger
logger = setup_logger("webhook-api", config.LOG_LEVEL)

# Initialize FastAPI app
app = FastAPI(title="Webhook API")

# Initialize database on startup
@app.on_event("startup")
async def startup():
    """Initialize database and validate config."""
    try:
        Config.validate()
    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        raise
    
    init_db()
    logger.info("Application started, database initialized")

# Request/Response Models
class MessageRequest(BaseModel):
    message_id: str
    from_: str = Field(alias="from")
    to: str
    ts: str
    text: Optional[str] = None
    
    class Config:
        allow_population_by_field_name = True
    
    @validator("message_id")
    def message_id_not_empty(cls, v):
        if not v or not v.strip():
            raise ValueError("message_id must be non-empty")
        return v
    
    @validator("from_")
    def from_is_valid_e164(cls, v):
        if not re.match(r'^\+\d+$', v):
            raise ValueError("from must be in E.164 format (e.g., +919876543210)")
        return v
    
    @validator("to")
    def to_is_valid_e164(cls, v):
        if not re.match(r'^\+\d+$', v):
            raise ValueError("to must be in E.164 format (e.g., +14155550100)")
        return v
    
    @validator("ts")
    def ts_is_valid_iso8601(cls, v):
        if not re.match(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$', v):
            raise ValueError("ts must be ISO-8601 UTC format (e.g., 2025-01-15T10:00:00Z)")
        return v
    
    @validator("text")
    def text_max_length(cls, v):
        if v and len(v) > 4096:
            raise ValueError("text must be max 4096 characters")
        return v

class MessageResponse(BaseModel):
    status: str

class Message(BaseModel):
    message_id: str
    from_: str = Field(alias="from")
    to: str
    ts: str
    text: Optional[str] = None
    
    class Config:
        allow_population_by_field_name = True

class MessagesListResponse(BaseModel):
    data: list[Message]
    total: int
    limit: int
    offset: int

class SenderStats(BaseModel):
    from_: str = Field(alias="from")
    count: int
    
    class Config:
        allow_population_by_field_name = True

class StatsResponse(BaseModel):
    total_messages: int
    senders_count: int
    messages_per_sender: list[SenderStats]
    first_message_ts: Optional[str] = None
    last_message_ts: Optional[str] = None

# Middleware for request/response logging
@app.middleware("http")
async def logging_middleware(request: Request, call_next):
    """Log all HTTP requests with timing."""
    request_id = generate_request_id()
    start_time = time.time()
    
    # Store request_id in state for use in endpoints
    request.state.request_id = request_id
    
    response = await call_next(request)
    
    # Calculate latency
    latency_ms = (time.time() - start_time) * 1000
    
    # Record metrics
    metrics.record_http_request(request.url.path, response.status_code)
    metrics.record_latency(latency_ms)
    
    # Log request
    logger_record = logger.makeRecord(
        logger.name,
        logger.level,
        "(none)",
        0,
        "",
        (),
        None
    )
    logger_record.request_id = request_id
    logger_record.method = request.method
    logger_record.path = request.url.path
    logger_record.status = response.status_code
    logger_record.latency_ms = round(latency_ms, 2)
    logger.handle(logger_record)
    
    return response

# Routes
@app.post("/webhook")
async def webhook(request: Request):
    """Ingest WhatsApp-like messages with HMAC validation."""
    request_id = request.state.request_id
    result = None
    message_id = None
    is_dup = False
    
    try:
        # Get raw body for signature verification
        body = await request.body()
        
        # Verify signature
        signature = request.headers.get("X-Signature")
        if not signature:
            result = "invalid_signature"
            metrics.record_webhook_request(result)
            return JSONResponse(
                {"detail": "invalid signature"},
                status_code=401
            )
        
        expected_signature = hmac.new(
            config.WEBHOOK_SECRET.encode(),
            body,
            hashlib.sha256
        ).hexdigest()
        
        if not hmac.compare_digest(signature, expected_signature):
            result = "invalid_signature"
            metrics.record_webhook_request(result)
            return JSONResponse(
                {"detail": "invalid signature"},
                status_code=401
            )
        
        # Parse JSON
        import json
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            result = "validation_error"
            metrics.record_webhook_request(result)
            return JSONResponse(
                {"detail": "Invalid JSON"},
                status_code=422
            )
        
        # Validate request
        try:
            msg = MessageRequest(**data)
        except Exception as e:
            result = "validation_error"
            metrics.record_webhook_request(result)
            return JSONResponse(
                {"detail": str(e)},
                status_code=422
            )
        
        message_id = msg.message_id
        
        # Insert into database
        success, is_dup = Storage.insert_message(
            message_id=msg.message_id,
            from_msisdn=msg.from_,
            to_msisdn=msg.to,
            ts=msg.ts,
            text=msg.text
        )
        
        if is_dup:
            result = "duplicate"
        else:
            result = "created"
        
        metrics.record_webhook_request(result)
        
        # Log webhook request
        logger_record = logger.makeRecord(
            logger.name,
            logger.level,
            "(none)",
            0,
            "",
            (),
            None
        )
        logger_record.request_id = request_id
        logger_record.message_id = message_id
        logger_record.dup = is_dup
        logger_record.result = result
        logger.handle(logger_record)
        
        return JSONResponse({"status": "ok"}, status_code=200)
    
    except Exception as e:
        result = "validation_error"
        metrics.record_webhook_request(result)
        logger.error(f"Webhook error: {str(e)}")
        return JSONResponse(
            {"detail": "Internal server error"},
            status_code=500
        )

@app.get("/messages")
async def get_messages(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    from_: Optional[str] = Query(None, alias="from"),
    since: Optional[str] = Query(None),
    q: Optional[str] = Query(None)
) -> MessagesListResponse:
    """List stored messages with pagination and filters."""
    try:
        messages, total = Storage.get_messages(
            limit=limit,
            offset=offset,
            from_msisdn=from_,
            since=since,
            q=q
        )
        
        # Convert to response format
        message_list = [
            Message(
                message_id=m["message_id"],
                from_=m["from_msisdn"],
                to=m["to_msisdn"],
                ts=m["ts"],
                text=m["text"]
            )
            for m in messages
        ]
        
        return MessagesListResponse(
            data=message_list,
            total=total,
            limit=limit,
            offset=offset
        )
    except Exception as e:
        logger.error(f"Error retrieving messages: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@app.get("/stats")
async def get_stats() -> StatsResponse:
    """Get message statistics."""
    try:
        stats = Storage.get_stats()
        
        # Convert to response format
        senders = [
            SenderStats(from_=s["from"], count=s["count"])
            for s in stats["messages_per_sender"]
        ]
        
        return StatsResponse(
            total_messages=stats["total_messages"],
            senders_count=stats["senders_count"],
            messages_per_sender=senders,
            first_message_ts=stats["first_message_ts"],
            last_message_ts=stats["last_message_ts"]
        )
    except Exception as e:
        logger.error(f"Error retrieving stats: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@app.get("/health/live")
async def health_live():
    """Liveness probe."""
    return {"status": "ok"}

@app.get("/health/ready")
async def health_ready():
    """Readiness probe."""
    if not is_db_ready():
        return JSONResponse(
            {"status": "not ready", "reason": "Database not accessible"},
            status_code=503
        )
    
    if not config.WEBHOOK_SECRET:
        return JSONResponse(
            {"status": "not ready", "reason": "WEBHOOK_SECRET not set"},
            status_code=503
        )
    
    return {"status": "ok"}

@app.get("/metrics")
async def get_metrics():
    """Prometheus-style metrics endpoint."""
    return PlainTextResponse(metrics.to_prometheus_format())
