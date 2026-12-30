# Order Lifecycle Project Skill

## Project overview

This is a multi-tenant order operations platform for e-commerce brands. It consolidates store orders, support decisions, billing gates, warehouse handoff, shipment tracking, returns, reverse logistics, refunds/exchanges, and operational reporting. The product must make the order and shipment history auditable and keep each organization's data isolated.

Primary sources: `architecture/Unified_Ecommerce_Order_Lifecycle_Platform_Specification_Rev2.pdf` (PRD/HLD/LLD revision 2.0) and the corrected flow in `architecture/Corrected_Operational_Workflow.mmd`. The other three `.mmd` files are duplicate copies. The architecture spec's PRD governs product scope; the corrected flow and section 5.2.4 govern payment-specific operational gates.

## Business workflow

Shopify and generic website integrations ingest orders idempotently. New orders enter Yet To Book and are routed by payment method.

### Prepaid

Support may cancel with a reason or confirm. Confirmed prepaid orders generate a bill directly and bypass Uniware. Missing attachment means Pending Bill Attachment. An attached bill makes the order eligible for warehouse handoff. Warehouse records a not-dispatched reason or dispatches with courier and tracking ID entered by Warehouse. Missing tracking information blocks dispatch and requires a reason.

### COD

Support records failed confirmation reasons and can retry; failed retries remain for follow-up. Address issues require another customer contact and remain pending if unresolved. A high-value COD order is either cancelled with reason or converted to prepaid when the customer agrees; conversion follows the prepaid path and bypasses Uniware. All-clear confirmation enters COD Confirmed. COD is booked in Uniware and Shiprocket, preferably same day. Persist assigned courier and tracking ID only after confirmed provider success. Generate the COD bill and require submission before warehouse handoff. Warehouse records a reason for non-dispatch; dispatch uses the existing Uniware/Shiprocket tracking reference.

### Pickup and tracking

After dispatch, monitor pickup separately from movement. COD expected pickup is the next day; prepaid pickup expectation is configurable. Missing scan by the expected window creates a deduplicated pickup-pending/missed-pickup alert. It is not In Transit. Fetch carrier events through supported authorized integrations; retain raw and normalized events, avoid duplicates, and prevent stale events from regressing the current state. Track pickup pending, in transit, out for delivery, delivered, RTO in transit, and RTO delivered. Capture RTO reasons.

### Broader platform scope

The PRD also specifies organizations and users, store connections, shipments, returns, reverse shipments, inspections, refund records, exchanges, customer profiles, analytics, webhooks, integration health, and audit history. Return policy and refund execution remain organization-configured; manual refund recording is the MVP assumption.

## Critical rules

- COD uses Uniware and Shiprocket; prepaid never uses Uniware.
- COD warehouse gate is a submitted bill PDF; prepaid gate is an attached bill PDF. The PDF is tenant-scoped, audited, and stored before the gate can pass.
- COD tracking is sourced from booking integrations; prepaid tracking is supplied by Warehouse.
- Record reasons for cancellation, failed confirmation/follow-up, non-dispatch, missing tracking, and RTO as applicable.
- Pickup Pending is distinct from In Transit.
- Workflow services enforce approved transitions. Do not permit arbitrary status patches.
- Every important action/event is timestamped, attributed, tenant-scoped, and auditable.
- Provider calls are asynchronous, idempotent, bounded-retry operations. Persist success only after confirmation.
- Verify current provider APIs, permissions, terms, and account capabilities before implementing a live adapter. Never invent integration credentials or responses.

## Technical architecture

- Frontend: React + Next.js + TypeScript (architecture specification baseline).
- Backend: Python + FastAPI + Pydantic + SQLAlchemy; REST APIs.
- Data: PostgreSQL with Alembic migrations; Redis and Celery for background work.
- Shape: multi-tenant modular monolith with event-driven background processing; provider adapters, webhook inbox/outbox, and normalized status engine.
- Integrations: Shopify, generic website API/webhooks, Shiprocket, Uniware for COD booking, and authorized carrier tracking adapters.
- Core areas: identity/organizations, stores/orders, support workflow, billing, bookings, warehouse, shipments/tracking, returns/reverse logistics/refunds/exchanges, analytics, notifications, integrations, audit.
- Local services are described in `docker-compose.yml`; secrets belong in a secret manager or untracked environment file.

## Coding conventions

- Use typed Python, Pydantic request/response schemas, async service/repository boundaries, and explicit domain enums.
- Use UUID primary keys, UTC timestamps, decimal money, organization-scoped foreign keys and queries, and migrations for schema changes.
- Keep provider-specific data and logic inside adapters. Preserve raw events while mapping to canonical statuses.
- Return consistent HTTP errors; log structured identifiers and redact credentials and unnecessary PII.
- Validate inputs, authenticate protected routes, authorize by organization membership and permission, and audit changes.
- Add workflow and integration tests for business changes, including invalid transitions, duplicate events, tenant isolation, and authorization.

## Modification instructions

1. Read this skill, project context, and workflow.
2. Inspect affected code, APIs, models, services, UI, and tests.
3. Identify workflow, tenant isolation, migration, and integration effects.
4. Implement narrowly without breaking unrelated behavior or inventing provider success.
5. Add/adjust tests for meaningful workflow changes and run relevant tests.
6. Update this skill if business rules/conventions change; update context/docs for implementation or architecture changes.
7. Add a dated changelog entry and report exact changes and verification.

## Development history and current state

- Initial workspace inspection found only `architecture/` source documents and four identical workflow diagrams; there was no application code or Git repository at the workspace root.
- Foundation documentation, Docker Compose, Next.js UI, FastAPI backend, tenant registration/auth, order workflow, shipment tracking events, return/refund/exchange APIs, and team access/password change are implemented. Alembic revisions `0001_initial`–`0005_membership_password_reset` run on API startup. Docker Desktop is available by full path in this runner; web, API, worker, PostgreSQL, and Redis are running. Docker Desktop declined workspace sharing, so application source runs from built images without bind mounts.
- Ten domain workflow tests pass. Smoke checks covered owner cookie auth, COD/prepaid dispatch, tenant isolation, tracking event dedupe, and a return through refund confirmation; frontend typecheck passes.
- Current gaps: provider integrations, organization membership administration, refresh/revocation and full auth hardening, return UI, polling/alerts, analytics reports, and production deployment/backup remain.
- Owner/admin member provisioning, team role assignment, and forced first-login password change are implemented; email delivery, role edit/deactivation, and password reset remain pending.
- No provider credentials or verified provider API contracts are present. Live integrations therefore require later credential/configuration and provider-readiness work.
- See `docs/PROJECT_CONTEXT.md`, `docs/DECISIONS.md`, and `docs/CHANGELOG.md` for the maintained implementation record.

