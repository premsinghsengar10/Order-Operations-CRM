# API Documentation

FastAPI generates the current OpenAPI schema at `/docs`. Implemented route groups are listed below; provider-backed integrations remain pending.

## Planned route groups

- `/api/v1/auth`: register owner workspace, login, logout, `/me`, list/create members, and change password. Browser sessions use an HTTP-only access cookie; bearer tokens are also returned for API clients. New team members must change the initial password. Password reset by email and refresh rotation are pending.
- `/api/v1/organizations`, `/members`, `/roles`: tenant setup and access administration.
- `/api/v1/stores`, `/integrations`: planned provider connection and health management; no routes are currently implemented.
- `/api/v1/orders`: create, list/search/filter, detail, and auditable timeline. `/orders/{id}/support` handles support decisions, manually attested COD booking references, and COD bill submission. `POST /orders/{id}/bill` accepts a PDF up to 10 MB; prepaid PDF attachment clears its bill gate, while COD PDF upload leaves submission pending. `GET /orders/{id}/bill` streams the tenant-scoped PDF. Non-PDF content is rejected.
- `/api/v1/orders/{id}/bookings`: COD booking reconciliation and bill submission state.
- `/api/v1/orders/{id}/dispatch`: payment-specific dispatch and not-dispatched reason.
- `/api/v1/shipments`: shipment list; `/shipments/{id}/events` reads and manually records normalized, deduplicated events.
- `/api/v1/dashboard/summary`: tenant-scoped totals by order/payment/shipment status.
- `/api/v1/returns`: create/list requests, approve/reject, record reverse shipment, receive, and inspect returned goods.
- `/api/v1/returns/{id}/refunds`, `/api/v1/refunds/{id}/confirm|fail`: record a manual refund; confirm only with a transaction reference or record failure.
- `/api/v1/returns/{id}/exchanges`, `/api/v1/exchanges/{id}/complete`: create exchange and complete only after replacement delivery.
- `/api/v1/analytics/summary`, `/daily-orders`, `/couriers`, `/team`: tenant-scoped metrics for an inclusive `from`/`to` order creation cohort. Export files and custom date dimensions are not implemented.
- `/api/v1/webhooks/{provider}`: planned signature-verified provider ingress and idempotent inbox; no webhook route is currently implemented.

## Contract rules

Authenticate protected routes, derive tenant context from membership, enforce role permissions, validate with Pydantic, paginate/filter/sort list endpoints, and return stable error codes. Workflow state changes are explicit commands handled by domain services, not unrestricted status PATCH. Provider booking values in the current support action are manually recorded confirmations; no live provider request is made. Shipment event entry is an authenticated correction path; signed provider webhooks are pending. Return requests require a delivered order and validate returnable quantities; refund/exchange completion requires recorded evidence. Bill uploads are tenant-scoped, limited to a PDF signature and 10 MB, and audited. COD submission and warehouse dispatch are blocked until a bill PDF exists; warehouse dispatch requires the payment-specific bill gate.

