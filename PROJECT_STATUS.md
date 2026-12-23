# OmniDesk — Project Status

Last updated: 2026-12-22

## Completed Work — All 7 Phases Complete

- **Phase 1 — Foundation**: Modular monolith structure, Docker Compose + PostgreSQL 16 persistent volume, FastAPI health check, 16-table initial Alembic migration (`037857db954f_initial_schema.py`), React 19 + TypeScript + Vite + Tailwind CSS v4.
- **Phase 2 — Authentication & Workspaces**: `refresh_tokens` migration (`49f90482add0_add_refresh_tokens.py`), Argon2 password hashing, `HttpOnly` cookie JWT + rotating refresh tokens, workspaces, RBAC (`owner`, `admin`, `agent`), strict tenant isolation, and Login/Register/Forgot Password/Workspaces/Dashboard UI.
- **Phase 3 — Core Inbox**: PostgreSQL-backed Unified Inbox APIs (conversations, messages, customers, platform identities, tags, internal notes, search/channel/status/unread filters, demo seeder) and responsive 3-column `InboxPage` UI.
- **Phase 4 — Mock Messaging & Real-Time WebSockets**: Organization-scoped `OrganizationConnectionManager`, authenticated & tenant-isolated `WS /api/v1/ws/organizations/{org_id}`, delivery status simulation (`sent` → `delivered` → `read`), `useInboxWebSocket` hook with reconnection, and live UI indicators.
- **Phase 5 — Integration Architecture**: `channel_credentials` migration (`43a0721e912a_add_channel_credentials.py`), encrypted-at-rest secret storage, `MessagingProvider` interface, official Meta WhatsApp Cloud API & Instagram Messaging API adapters + mock adapters, HMAC-SHA256 webhook verification & deduplication, and `IntegrationsPage` UI.
- **Phase 6 — CRM & Analytics**: Searchable/filterable Customer CRM directory with non-auto-merge identity separation and editable contact details; database-backed Analytics dashboard (KPIs, WhatsApp vs Instagram volume, status breakdown, agent performance, date-range filters, CSV export).
- **Phase 7 — Hardening & Deployment**:
  - `SecurityHeadersMiddleware` (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, HSTS in production).
  - `RateLimitMiddleware` (sliding-window rate limiter on auth endpoints).
  - Safe global exception handler (structured JSON logging, no stack traces leaked).
  - Tenant-isolated attachment storage (`storage_service.py`, `attachments.py`) with MIME allowlist and 5 MB limit.
  - Production `frontend/Dockerfile`, `deploy/nginx/omnidesk.conf`, `docker-compose.prod.yml`, `scripts/backup_db.sh`, `scripts/restore_db.sh`, and comprehensive `README.md`.

## Tests Run
- **Backend (`docker compose exec -T backend pytest -v`)**: **16 passed** across all 7 phases + post-Phase-7 fixes (`test_analytics_status_transitions_and_multi_org_isolation`).
- **Frontend Tests (`npm --prefix frontend run test`)**: `InboxPage.test.tsx` PASSED.
- **Frontend Production Build (`npm --prefix frontend run build`)**: `tsc -b && vite build` PASSED (0 TypeScript errors).

## Recent Fixes
- **Official WhatsApp & Instagram Brand Icons**: Added `ChannelIcons.tsx` (`WhatsAppIcon` in `#25D366`, `InstagramIcon` with official Instagram gradient, and `ChannelBadge`) across Inbox, Customers CRM, Integrations, and Analytics.
- **Live Analytics Status Updates**: Fixed TanStack Query invalidation for `["analytics", orgId]` in `InboxPage.tsx` and `useInboxWebSocket.ts`, subscribed `AnalyticsPage.tsx` to `useInboxWebSocket` with `staleTime: 0` / `refetchOnMount: "always"`, and updated `analytics_service.py` to include `updated_at` within date ranges with `distinct()` to prevent duplicate counting.

## Remaining Limitations
- Production Meta WhatsApp/Instagram accounts are intentionally not connected (`INTEGRATION_MODE=mock`).
- In-process WebSocket manager and rate limiter are designed for single-instance MVP; swap to Redis when scaling horizontally.
- Production HTTPS/TLS certificates and SMTP credentials must be provisioned on the target host before going live.
