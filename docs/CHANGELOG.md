# Changelog

## 2026-12-30 — Lifecycle flow API tests

- **Added:** API-level flow tests for COD, prepaid, support follow-up and cancellation, warehouse dispatch, shipment tracking/RTO, returns/reverse logistics, refund success/failure, and exchange fulfillment.
- **Modified:** Tracking event ingestion now reads the prior latest event before inserting a new event, preventing a late scan from being treated as current; naive database timestamps are normalized to UTC for consistent comparisons.
- **Tests:** Nineteen backend tests passed, including the new end-to-end flow scenarios.

## 2026-12-30 — Initial project foundation

- **Added:** Persistent agent instructions/skill/context, workflow and architecture documentation, FastAPI/SQLAlchemy base, Celery setup, Docker Compose, environment template, and Next.js shell.
- **Modified:** None; workspace initially had architecture documents only.
- **Tests:** Initial Python compilation and JSON config checks passed.
- **Outstanding:** Business APIs, persistence models, auth, and integration work were not yet present.

## 2026-12-30 — Local Compose startup adjustment

- **Added:** Docker Desktop was started; API/worker images and PostgreSQL/Redis images were built and started.
- **Modified:** Removed app bind mounts because Docker Desktop declined sharing the workspace folder. App source is built into images; rebuild after edits.
- **Tests:** Compose config validated; DB and Redis health checks passed; API health returned OK.

## 2026-12-30 — Identity, order operations, tracking, and returns

- **Added:** Argon2 password hashing, JWT HTTP-only browser cookie, registration/login/logout/me, tenant membership role checks, order creation/search/detail/timeline, support/billing commands, warehouse dispatch, deduplicated normalized tracking events, shipment transitions, dashboard aggregate endpoint, return/reverse shipment/inspection/refund/exchange records and gated commands, interactive Next.js order workspace; and tenant-scoped analytics for date cohorts, daily orders, courier outcomes, and team actions.
- **Modified:** Compose runs the web app and applies Alembic revisions before API startup. Added tenant-aware composite relationships and initial transition tests.
- **APIs affected:** Authentication; orders/support/dispatch/timeline; shipments/events; dashboard summary; returns/decisions/reverse shipment/receipt/inspection; refunds and exchanges.
- **Database changes:** Alembic `0001_initial`, `0002_tracking_events`, `0003_returns_finance`, `0004_schema_alignment`, and `0005_membership_password_reset`.
- **Workflow changes:** COD/prepaid paths and bill gates are enforced as specified. COD booking refs are manually recorded only after provider success is confirmed by a user. Warehouse tracking ownership is enforced. Carrier events are manual until adapters exist. Returns require delivery and inspection evidence; refund/exchange completion requires evidence.
- **Tests:** Ten workflow unit tests passed in API container; frontend TypeScript check passed. Database-backed smoke checks passed for cookie auth, COD/prepaid dispatch, tenant isolation, tracking dedupe, and return through confirmed refund. Web returned HTTP 200 and API health returned OK.
- **Outstanding:** Live provider integrations/webhooks, user invitations, tracking polling/alerts, complete reverse-flow UI, analytics exports, and production hardening remain.

## 2026-12-30 — Team access

- **Added:** Owner/admin member list and provisioning endpoints, role assignment constraints, first-login password change requirement, password update endpoint, and team access panel in the web app.
- **Modified:** Added `must_change_password` to users with Alembic revision `0005_membership_password_reset`; updated auth/API/context documentation.
- **APIs affected:** `/auth/members`, `/auth/change-password`, and `/auth/me` response.
- **Workflow changes:** None.
- **Tests:** Container rebuilt; migration applied. Alembic check reported no schema drift, ten workflow tests passed, frontend TypeScript check passed, warehouse role was allowed to dispatch but denied support action, and first-login password change was verified.
- **Outstanding:** Email-based invitation/reset, member deactivation/role editing, and production auth hardening remain.


## 2026-12-30 — Dashboard views

- **Added:** Warehouse and tracking queues, returns listing and return request creation for delivered orders, date-filtered analytics summary and report tables, responsive navigation and analytics styling.
- **Modified:** Context and API documentation now distinguish implemented analytics endpoints from planned exports, webhooks, provider integrations, and full reverse-flow UI.
- **Tests:** Frontend typecheck could not run on the host because dependencies are absent; Docker frontend typecheck passed after the final UI change; workflow tests passed (10); Alembic reports no schema drift; API health returned OK and web returned HTTP 200.
- **Outstanding:** Full return decision/refund/exchange UI, integrations, analytics exports, and production readiness remain.

## 2026-12-30 — Local demo workspace

- **Added:** Local Order Operations Demo tenant and owner account plus six sample orders (three COD, three prepaid) through the application APIs. All orders remain in YET_TO_BOOK; no booking, billing, dispatch, or delivery is fabricated.
- **Modified:** README documents the demo account email and dataset; the generated password is not stored in the repository.
- **Verification:** Logged in with the demo owner and read back six orders from the tenant-scoped API.
- **Outstanding:** Demo data is in the current PostgreSQL volume; deleting it with docker compose down -v removes the demo tenant and orders.

## 2026-12-30 — PDF bills and lifecycle guidance

- **Added:** Tenant-scoped PDF bill storage/download, order detail bill links, PDF upload validation (10 MB limit, extension and signature), a five-stage lifecycle guide with COD/prepaid lanes, and an order detail progress stepper.
- **Modified:** Prepaid attachment now requires a PDF; COD PDF upload leaves the separate submission gate pending; COD submission and warehouse dispatch require stored bill PDF evidence. Added Alembic revision 0006_bill_documents and multipart upload dependency.
- **Tests:** Fourteen workflow/PDF validation tests passed; frontend TypeScript check passed; Alembic found no drift. Disposable API smoke check verified upload/download byte match, prepaid gate progression, and cross-tenant 404; temporary test tenant was removed.
- **Outstanding:** PDF malware scanning and provider-generated bill integration remain production work; COD provider confirmation remains manual until credentials and adapters are configured.
