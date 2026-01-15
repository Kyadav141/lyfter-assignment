# Lyftr AI Backend Assignment - Webhook API

A production-style FastAPI service that ingests WhatsApp-like messages with HMAC-SHA256 signature validation, idempotency guarantees, and comprehensive observability.

## Features

- **Webhook Ingestion** (`POST /webhook`): Ingest messages exactly once with HMAC-SHA256 signature validation
- **Message Retrieval** (`GET /messages`): List stored messages with pagination and filtering
- **Analytics** (`GET /stats`): Message-level statistics and sender analytics
- **Health Probes** (`GET /health/live`, `GET /health/ready`): Kubernetes-ready health checks
- **Metrics** (`GET /metrics`): Prometheus exposition format metrics
- **Structured Logging**: JSON logs with request tracking and message details
- **SQLite Storage**: Persistent storage with idempotency via database constraints
- **Docker Compose**: Multi-stage Docker build with health checks

## Quick Start

### Prerequisites
- Docker and Docker Compose

### Running

\`\`\`bash
# Start the service
make up

# View logs
make logs

# Shutdown
make down
\`\`\`

The API will be available at `http://localhost:8000`.

## API Endpoints

### POST /webhook
Ingest a new message with HMAC signature validation.

**Request:**
\`\`\`bash
BODY='{"message_id":"m1","from":"+919876543210","to":"+14155550100","ts":"2025-01-15T10:00:00Z","text":"Hello"}'
SIGNATURE=$(echo -n "$BODY" | openssl dgst -sha256 -hmac "testsecret" -r | cut -d' ' -f1)

curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIGNATURE" \
  -d "$BODY"
\`\`\`

**Response:**
\`\`\`json
{"status": "ok"}
\`\`\`

### GET /messages
List messages with pagination and filtering.

**Query Parameters:**
- `limit` (optional, 1-100, default: 50): Number of results per page
- `offset` (optional, default: 0): Pagination offset
- `from` (optional): Filter by sender phone number
- `since` (optional): Filter by timestamp (ISO-8601 UTC, e.g., `2025-01-15T10:00:00Z`)
- `q` (optional): Free-text search in message text

**Example:**
\`\`\`bash
curl "http://localhost:8000/messages?limit=10&offset=0&from=+919876543210"
\`\`\`

**Response:**
\`\`\`json
{
  "data": [
    {
      "message_id": "m1",
      "from": "+919876543210",
      "to": "+14155550100",
      "ts": "2025-01-15T10:00:00Z",
      "text": "Hello"
    }
  ],
  "total": 100,
  "limit": 10,
  "offset": 0
}
\`\`\`

### GET /stats
Get message statistics.

**Response:**
\`\`\`json
{
  "total_messages": 123,
  "senders_count": 10,
  "messages_per_sender": [
    {"from": "+919876543210", "count": 50},
    {"from": "+911234567890", "count": 30}
  ],
  "first_message_ts": "2025-01-10T09:00:00Z",
  "last_message_ts": "2025-01-15T10:00:00Z"
}
\`\`\`

### GET /health/live
Liveness probe - returns 200 when running.

### GET /health/ready
Readiness probe - returns 200 when database is accessible and WEBHOOK_SECRET is set.

### GET /metrics
Prometheus-style metrics.

**Response:**
\`\`\`
http_requests_total{path="/webhook",status="200"} 15
webhook_requests_total{result="created"} 10
webhook_requests_total{result="duplicate"} 5
request_latency_ms_bucket{le="100"} 20
\`\`\`

## Environment Variables

Configure via environment variables (12-factor app):

- `WEBHOOK_SECRET` (required): Secret key for HMAC-SHA256 signature validation
- `DATABASE_URL` (optional, default: `sqlite:////data/app.db`): Database connection string
- `LOG_LEVEL` (optional, default: `INFO`): Logging level (DEBUG, INFO, WARNING, ERROR)

## Design Decisions

### HMAC Signature Verification
The `/webhook` endpoint validates all incoming requests using HMAC-SHA256:
- The signature is computed over the raw request body bytes
- Comparison uses `hmac.compare_digest()` to prevent timing attacks
- Invalid signatures return 401 with no database changes

### Pagination Contract
The `/messages` endpoint implements cursor-free offset pagination:
- Returns `total` count of matching records (not just the page)
- Results are deterministically ordered by `ts ASC, message_id ASC`
- Filters (`from`, `since`, `q`) are applied before pagination
- This ensures consistent results across multiple requests

### Idempotency
Idempotency is enforced via database constraints and application logic:
- SQLite table has `PRIMARY KEY (message_id)` for uniqueness
- Duplicate inserts are caught and return 200 (idempotent)
- The application gracefully handles duplicates without stack traces

### Metrics & Observability
Prometheus-style metrics track:
- HTTP requests by path and status code
- Webhook outcomes (created, duplicate, invalid_signature, validation_error)
- Request latency in milliseconds with histogram buckets

Structured JSON logs include:
- `request_id`: Unique ID per request for distributed tracing
- `latency_ms`: Request processing time
- For webhooks: `message_id`, `dup` (boolean), and `result` enum

### Stats Implementation
The `/stats` endpoint uses SQL aggregation for performance:
- `total_messages`: COUNT(*)
- `senders_count`: COUNT(DISTINCT from_msisdn)
- `messages_per_sender`: Top 10 senders via GROUP BY with ORDER BY DESC
- Timestamps: MIN(ts) and MAX(ts) with NULL handling for empty database

## Setup Used

VSCode + Python extension + optional Claude/ChatGPT for implementation guidance

## Project Structure

\`\`\`
/app
  main.py            # FastAPI app, middleware, routes
  models.py          # SQLite initialization
  storage.py         # Database operations (select, insert)
  logging_utils.py   # JSON logger and request ID generation
  metrics.py         # Prometheus metrics collection
  config.py          # Environment variable loading
/tests
  test_webhook.py    # Webhook signature, validation, idempotency
  test_messages.py   # Pagination and filtering
  test_stats.py      # Stats correctness
Dockerfile          # Multi-stage build
docker-compose.yml  # Service configuration with volumes
Makefile            # make up, make down, make logs targets
main.py             # Entry point for local development
requirements.txt    # Python dependencies
README.md           # This file
\`\`\`

## Running Tests

\`\`\`bash
make test
\`\`\`

Tests use pytest with async support and an in-memory test database.
