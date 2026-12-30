# Project Context

## Product and source of truth

Unified E-commerce Order Lifecycle Platform; multi-tenant SaaS operations layer for Indian D2C/e-commerce brands. The primary architecture source is `architecture/Unified_Ecommerce_Order_Lifecycle_Platform_Specification_Rev2.docx` and its PDF rendering. The corrected operational flow is `architecture/Corrected_Operational_Workflow.mmd`; the three numbered Mermaid files are duplicates.

The PRD includes order ingestion, forward shipments, returns, reverse logistics, refunds/exchanges, analytics, integration monitoring, and audit. The corrected flow and PRD section 5.2.4 preserve separate COD and prepaid operational paths.

## Current architecture

Modular monolith: Next.js + TypeScript frontend; FastAPI + Pydantic + SQLAlchemy backend; PostgreSQL/Alembic; Redis + Celery worker. Provider adapters, webhook processing, and tracking jobs are planned. Compose runs web, API, worker, database, and Redis.

## Current implementation status

Implemented: tenant registration/login and membership-backed role checks; owner/admin member creation with forced initial password change; password update; HTTP-only access cookie; order create/search/detail/timeline; support actions; tenant-scoped bill PDF upload/download; payment-specific warehouse dispatch requiring the PDF gate; shipment creation; manual normalized tracking event storage/deduplication and status transitions; dashboard summary endpoint; return/reverse-shipment/inspection/refund/exchange APIs; order, warehouse, tracking, returns, date-filtered analytics, and order-stage guide views; PDF bill document upload/download; team access panel. Analytics endpoints cover order cohorts, daily order counts, courier outcomes, and audited team actions. The returns UI lists requests and can create a request for a delivered order; the remaining review/reverse/inspection/refund/exchange commands are API-only. No live provider integration is implemented.

## Database

Alembic revisions `0001_initial` through `0006_bill_documents` create organization, identity, order, shipment/tracking, return/reverse shipment, inspection, refund, exchange, and audit tables. Tenant-aware composite foreign keys protect supported parent-child relationships. See `DATABASE_DESIGN.md`.

## APIs and integrations

Current endpoint groups are in `API_DOCUMENTATION.md`; generated docs are at `http://localhost:8000/docs`. Shopify, Uniware, Shiprocket, and courier credentials are absent. COD booking references can only be recorded after an authorized user confirms provider success; the current endpoint does not call providers. Tracking entry is manual, not a signed webhook endpoint.

## Run locally

From repository root:

```powershell
docker compose up --build -d
```

Open the UI at `http://localhost:3000`, API at `http://localhost:8000`, and API docs at `http://localhost:8000/docs`. PostgreSQL is on port 5432 and Redis on port 6379. API startup applies Alembic migrations. App code is built into images because Docker Desktop declined workspace bind mounts; rebuild after source changes. Services are running and health checks passed.

## Verification performed

- Ten workflow unit tests pass inside the API container.
- Smoke calls verified owner registration, HTTP-only cookie authentication, COD and prepaid dispatch, cross-tenant access returning 404, shipment event deduplication/state update, and a delivered return through refund confirmation.
- Frontend TypeScript check passed; web returned HTTP 200; API health returned OK.

## Known limitations and next work

- No email-based user invitation or member role-change/deactivation endpoint; owner/admin creates a member with an initial password that must be changed at first login.
- No refresh rotation/revocation, CSRF token defense, login rate limiting, or production secret manager configuration.
- Confirmation attempts, bills, and provider bookings are currently represented by order fields plus audit events instead of dedicated lifecycle records.
- Implement Shopify ingestion, verified webhooks/inbox/outbox, live Uniware/Shiprocket booking, and carrier adapters after provider access is supplied and verified.
- Add scheduled tracking/pickup alerts, delivery estimates, integration health, and provider retries.
- Complete return/refund/exchange workflow UI; add analytics export and richer filters; notifications; broader API/security test coverage; deployment, backup/restore, and observability.
