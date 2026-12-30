# System Architecture

## Baseline

Follow the Rev 2 HLD: a multi-tenant modular monolith with event-driven background processing. Next.js/React/TypeScript serves the operations UI. FastAPI exposes REST resources and workflow commands. PostgreSQL is the durable source of truth; SQLAlchemy and Alembic manage persistence/schema. Redis and Celery handle imports, provider calls, tracking, notifications, and reporting asynchronously.

## Component boundaries

- Identity and tenant access: users, organizations, memberships, roles, permissions, sessions.
- Commerce: stores, order ingestion, customers, orders, line items, support decisions.
- Fulfillment: bills, Uniware/Shiprocket bookings, warehouse dispatch.
- Shipment: courier registry, shipment records, event normalization, pickup monitoring.
- Returns: requests, item quantities, approvals, reverse shipments, inspections, refund/exchange records.
- Platform: webhook inbox/outbox, audit, integration health, notifications, analytics.

Provider adapters translate external APIs into internal contracts. Domain services enforce transitions and gates. Webhook receipt verifies signatures when supported and persists an inbox record plus outbox event transactionally before acknowledging. Workers use tenant context, idempotency keys, bounded retries, correlation IDs, and explicit terminal failure states.

## Deployment and local topology

Compose runs API, worker, PostgreSQL, and Redis. The frontend is independently runnable with Next.js. Production deployment, object storage, managed secrets, monitoring, backups, and scaling topology remain to be selected and documented before pilot.

## Security and reliability

Tenant-scoped repository access and composite constraints; secure password hashing/session rotation; permission checks on every protected route; encrypted provider credentials; signed webhook verification; private file storage; PII-minimized logs; audit trails; retry-safe jobs; and observable integration freshness/failures. Never let an external call attempt alone mark a business action complete.

