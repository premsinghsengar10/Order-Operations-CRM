# Status Transitions

Use separate state dimensions so a bill, support decision, warehouse dispatch, and carrier event are not collapsed into one status.

## Order/support and billing path

`YET_TO_BOOK` routes into COD or PREPAID. Support records confirmation attempts and reasons. Prepaid confirmation leads to direct bill generation, then `PENDING_BILL_ATTACHMENT` or `READY_FOR_WAREHOUSE_HANDOFF`. COD confirmation leads to provider booking, then bill generation and `PENDING_BILL_SUBMISSION` or `READY_FOR_WAREHOUSE_HANDOFF`. Cancellation requires a reason. High-value COD conversion is audited and continues on the prepaid path.

## Warehouse path

Eligible COD orders require submitted bill and retain provider courier/tracking data. Eligible prepaid orders require attached bill; Warehouse supplies courier and tracking. `NOT_DISPATCHED` requires a reason and remains pending. `DISPATCHED` is recorded only after the warehouse action is confirmed and required shipment data exists.

## Shipment path

Track pickup state independently: `PICKUP_PENDING`, `PICKED_UP` (when supported). Normalized movement states include `IN_TRANSIT`, `OUT_FOR_DELIVERY`, `DELIVERED`, `RTO_IN_TRANSIT`, and `RTO_DELIVERED`. Preserve every raw/normalized event, deduplicate logical repeats, and retain late events without regressing current state unless an explicit correction rule applies. A carrier may omit intermediate scans; accept explicit later carrier states, but never infer movement from dispatch or elapsed time. RTO delivery requires reason metadata. Unknown provider statuses remain visible as unmapped events for review.

## Enforcement

Transitions belong to workflow services and must be authorized and tenant-scoped. Invalid transitions return a stable conflict/validation error. Persist actor, timestamp, reason, and old/new values in audit history. COD/prepaid gates are enforced in `backend/app/domain/workflow.py`; shipment transitions are listed as `SHIPMENT_TRANSITIONS`. Booking confirmation currently records references supplied by an authorized user and is not an automated integration. Carrier event ingestion is manual until signed webhook/polling adapters are implemented.

## Return and reverse lifecycle

`REQUESTED` → `APPROVED` or `REJECTED` → `REVERSE_IN_TRANSIT` → `RECEIVED` → inspection outcome. Inspection can set `REFUND_PENDING`, `EXCHANGE_PENDING`, or `REJECTED`. Refund records begin `PENDING` and become `COMPLETED` only with an authorized manual transaction reference; failures become `FAILED` with a reason. Exchange records begin `PENDING_FULFILLMENT` and complete only after the replacement order has a delivered shipment. Returns require a delivered original shipment; quantities account for active/completed requests.

