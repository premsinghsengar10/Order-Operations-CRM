# Architecture Decisions

## ADR-001: Modular monolith for MVP

**Decision:** Use a multi-tenant modular monolith with event-driven background processing. **Reason:** Rev 2 specifies this as the baseline; it keeps workflow transactions coherent while provider calls run asynchronously. Reconsider only with operational evidence.

## ADR-002: Architecture stack baseline

**Decision:** Next.js/React/TypeScript, FastAPI/Pydantic/SQLAlchemy, PostgreSQL/Alembic, Redis/Celery. **Reason:** These are the explicit Rev 2 HLD/LLD choices. The pasted prompt's Vite preference differs; the supplied project architecture is treated as authoritative for this repository.

## ADR-003: Payment-specific workflow gates

**Decision:** COD uses Uniware + Shiprocket and requires bill submission before warehouse handoff; prepaid bypasses Uniware and requires bill attachment. **Reason:** Corrected flow and Rev 2 section 5.2.4. This is a business rule, not an implementation convenience.

## ADR-004: Shipment event history is append-oriented

**Decision:** Store raw and normalized tracking events and compute current state via transition rules. **Reason:** Supports audit, deduplication, late/out-of-order events, and provider reconciliation.

## ADR-005: Provider success requires confirmation

**Decision:** Persist booking/dispatch/delivery completion only after a confirmed provider or user action; reconcile uncertain outcomes. **Reason:** Avoid duplicate or false operational success.

## Open decisions

Verify provider API versions, webhook topics, credentials, Uniware/Shiprocket account permissions, storage/secret-management providers, production hosting, retention policy, and organization-specific return/refund rules before production.

