# OmniDesk — Unified Omnichannel Customer Messaging Platform

OmniDesk is a production-minded, multi-tenant unified customer messaging platform built with **FastAPI**, **PostgreSQL**, **WebSockets**, and **React + TypeScript + Tailwind CSS**.

## Implemented Features (MVP)

- **Multi-Tenant Authentication & Workspaces**:
  - Argon2 password hashing (`argon2-cffi`), JWT access tokens + database-backed rotating refresh tokens in `HttpOnly` cookies (no tokens in `localStorage` or frontend JS).
  - Workspace creation, membership & RBAC (`owner`, `admin`, `agent`), last-owner protection, and strict backend organization-level isolation.
- **Unified Inbox (3-Column SaaS UI)**:
  - Real PostgreSQL persistence for WhatsApp & Instagram conversations in **Mock Mode**.
  - Search, channel filter, status filter (`open`, `pending`, `resolved`), unread filter, unread badges, tags, and internal team notes.
  - `Enter` to send / `Shift+Enter` for newline, one-click demo data seeder, and Simulate Incoming Message modal.
- **Real-Time WebSockets & Delivery Status Simulation**:
  - Authenticated, organization-scoped `WS /api/v1/ws/organizations/{org_id}` with exponential-backoff reconnection and ping/pong keepalive.
  - Live `message.created`, `message.status_updated` (`sent` → `delivered` → `read`), and `conversation.updated` events.
- **Official Meta Integration Architecture (Prepared — Mock Mode Active)**:
  - Common `MessagingProvider` interface with official Meta `WhatsAppCloudAdapter`, `InstagramMessagingAdapter`, and mock adapters.
  - HMAC-SHA256 webhook signature verification (`X-Hub-Signature-256`), `webhook_events` persistence, idempotent deduplication, and encrypted-at-rest credential storage (`channel_credentials`).
- **Customer CRM & Analytics**:
  - Searchable, filterable customer directory with non-auto-merge platform identity separation and complete conversation history.
  - Database-backed analytics dashboard (KPIs, WhatsApp vs Instagram volume, status breakdown, agent performance, date-range filters, and CSV export).
- **Hardening & Deployment Readiness**:
  - Security headers middleware, sliding-window rate limiting on auth endpoints, safe global error handling, tenant-isolated attachment storage, Nginx reverse proxy config, production Docker Compose, and PostgreSQL backup/restore scripts.

## Architecture & Tech Stack

- **Frontend**: React 19, TypeScript, Vite, Tailwind CSS v4, TanStack Query, React Router, Axios, Lucide React, Vitest.
- **Backend**: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PostgreSQL 16, Argon2, PyJWT, WebSockets, Pytest.
- **Deployment**: Docker, Docker Compose, Uvicorn, Nginx reverse proxy.

## Folder Structure

```text
OmniDesk AI/
├── backend/
│   ├── app/
│   │   ├── api/routes/       # auth, organizations, inbox, attachments, crm, analytics, integrations, webhooks, ws, health
│   │   ├── core/             # config, database, logging, security, secrets
│   │   ├── integrations/     # MessagingProvider base, whatsapp/, instagram/, registry
│   │   ├── middleware/       # security headers & rate limiting
│   │   ├── models/           # 18 SQLAlchemy 2 multi-tenant models
│   │   ├── schemas/          # Pydantic request/response schemas
│   │   ├── services/         # business logic & storage
│   │   └── websocket/        # organization-scoped connection manager
│   ├── migrations/           # Alembic migrations
│   └── tests/                # Pytest suite (15 tests)
├── frontend/                 # React + TypeScript + Vite + Tailwind CSS
├── deploy/nginx/             # Production Nginx reverse proxy config
├── scripts/                  # PostgreSQL backup & restore scripts
├── docker-compose.yml        # Local development
├── docker-compose.prod.yml   # Production deployment
└── .env.example              # Environment variable template
```

## Local Development Setup

1. Copy `.env.example` to `.env` and adjust values as needed (no Meta credentials required for Mock Mode).
2. Start PostgreSQL and the FastAPI backend:
   ```bash
   docker compose up -d --build
   ```
3. Apply database migrations:
   ```bash
   docker compose exec -T backend alembic upgrade head
   ```
4. Start the frontend dev server:
   ```bash
   npm --prefix frontend install
   npm --prefix frontend run dev
   ```
5. Open `http://localhost:5173`, register your Owner account and workspace, and click **Load Demo Conversations** in the Unified Inbox.
6. Interactive API documentation (OpenAPI/Swagger) is available at `http://localhost:8001/docs` (or your configured `BACKEND_PORT`).

## Running Tests

```bash
# Backend test suite
docker compose exec -T backend pytest -v

# Frontend tests & production build
npm --prefix frontend run test
npm --prefix frontend run build
```

## Official Meta Integration Setup (Future Real Mode)

OmniDesk runs in `INTEGRATION_MODE=mock` by default. To enable real messaging later:

### WhatsApp Business Platform Cloud API
1. Create a Meta App in Meta for Developers and add the **WhatsApp** product.
2. Configure an HTTPS webhook pointing to `https://<your-domain>/api/v1/webhooks/whatsapp/<org_id>` and verify using `GET /api/v1/webhooks/meta` with `META_WEBHOOK_VERIFY_TOKEN`.
3. Store your Meta App ID, App Secret, WABA ID, Phone Number ID, and permanent System User Access Token in the **Integrations** page.
4. Set `INTEGRATION_MODE=real` in your production environment. Respect WhatsApp's 24-hour customer service window and template message rules.

### Instagram Messaging API
1. Ensure the Instagram account is an **eligible Professional account** linked to a Facebook Page with messaging permissions enabled.
2. Configure the HTTPS webhook pointing to `https://<your-domain>/api/v1/webhooks/instagram/<org_id>`.
3. Store your Instagram Professional Account ID, App Secret, and Access Token in the **Integrations** page.

## Production Deployment, Backups & Rollback

1. Provision a server with Docker, Docker Compose, and TLS certificates (e.g., Let's Encrypt/Certbot).
2. Configure `.env` with strong `POSTGRES_PASSWORD`, `JWT_SECRET_KEY`, and `CORS_ORIGINS`.
3. Build and start the production stack:
   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   docker compose -f docker-compose.prod.yml exec -T backend alembic upgrade head
   ```
4. **Backups**: Run `./scripts/backup_db.sh` on a cron schedule to archive compressed PostgreSQL dumps.
5. **Rollback**:
   - Application rollback: check out the previous git tag and re-run `docker compose -f docker-compose.prod.yml up -d --build`.
   - Database rollback: run `alembic downgrade -1` or restore a snapshot via `./scripts/restore_db.sh <backup.sql.gz>`.

## Security Considerations & Current Limitations

- **Secrets**: Encrypted at rest in `channel_credentials` and never returned to the frontend; auth tokens live in `HttpOnly` cookies only.
- **Mock Mode**: Real Meta API calls are blocked while `INTEGRATION_MODE=mock`.
- **Single-Instance WebSockets & Rate Limiting**: In-process for MVP; swap to Redis when scaling horizontally across multiple backend workers.
- **SMTP**: Password-reset email delivery requires configuring `SMTP_*` variables in production.
- **Roadmap**: Facebook Messenger, Website Live Chat, Email channel, Redis Pub/Sub horizontal scaling, and S3/GCS attachment storage.
