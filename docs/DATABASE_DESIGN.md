# Database Design

## Conventions

PostgreSQL; UUID identifiers; UTC timestamps; decimal monetary values plus currency; explicit enums or constrained codes; organization ID on tenant-owned records; foreign keys and tenant-aware composite constraints; soft deletion only where product retention rules require it. Schema changes require Alembic migrations.

## Entity groups from Rev 2

| Area | Planned entities | Key relationships |
|---|---|---|
| Identity | organizations, users, memberships, roles, permissions, sessions/API keys | Membership joins a user to an organization and assigned role(s). |
| Commerce | stores, customers, orders, order_items, confirmation_attempts | Store and customer own source orders; order owns immutable item snapshots and attempts. |
| Billing/booking | bills/documents, integration_bookings | Order has payment-specific bill state and provider booking references. |
| Fulfillment | shipments, shipment_items, tracking_events | Order may have shipments; shipment owns courier/AWB and event history. |
| Integration | provider_connections, webhook_inbox, outbox_events, sync_runs | Provider events are deduplicated and traceable to a connection and tenant. |
| Returns | return_requests, return_items, reverse_shipments, inspections | Return request references order/items; reverse parcel and inspection are separately tracked. |
| Finance/exchange | refund_records, exchanges | Refund completion is recorded only after confirmation; exchanges link replacement fulfillment. |
| Operations | audit_events, notifications, integration_health | Append-only actions and operational alerts are tenant-scoped. |

## Implemented initial schema

Alembic revisions `0001_initial`–`0006_bill_documents` create `organizations`, `users`, `memberships`, `orders`, `order_items`, `shipments`, `tracking_events`, `audit_events`, `return_requests`, `return_items`, `reverse_shipments`, `return_inspections`, `refund_records`, and `exchange_records`, and tenant-scoped `bill_documents` with PDF bytes, filename, SHA-256 digest, size, uploader, and timestamp. Shipment/order, tracking/shipment, return/order, reverse-shipment/return, refund/return, and exchange/return composite foreign keys include organization ID. Tracking events are unique by shipment and fingerprint. Store connections, webhook inbox/outbox, customer profiles, notifications, and integration health remain planned.

## Important constraints

Unique source order key per organization/store/provider; unique provider webhook/event key where available; unique logical tracking-event fingerprint per shipment; valid quantities for returns; no cross-tenant references; and auditable old/new state, actor, reason, timestamp. Shipment status and order support/billing/warehouse lifecycle are separate dimensions. Full field-level dictionary and indexes will be expanded alongside initial migrations.

