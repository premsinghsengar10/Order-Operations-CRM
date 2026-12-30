from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.dependencies import Actor, current_actor
from app.db.base import Base
from app.db.models import Membership, Organization, User
from app.db.session import get_db
from app.domain.workflow import Role
from app.main import app


@pytest_asyncio.fixture
async def flow_api() -> AsyncIterator[tuple[httpx.AsyncClient, dict[str, Role], UUID]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    organization_id = uuid4()
    user_id = uuid4()
    async with sessions() as session:
        organization = Organization(id=organization_id, name="Flow Test", slug=f"flow-{organization_id.hex[:12]}")
        user = User(id=user_id, email=f"{organization_id.hex}@example.test",
                    full_name="Flow Tester", password_hash="unused")
        session.add_all([organization, user])
        await session.flush()
        session.add(Membership(organization_id=organization_id, user_id=user_id, role=Role.OWNER))
        await session.commit()

    role_context = {"role": Role.OWNER}

    async def override_db() -> AsyncIterator:
        async with sessions() as session:
            yield session

    async def override_actor() -> Actor:
        return Actor(user_id=user_id, organization_id=organization_id,
                     role=role_context["role"], email=f"{organization_id.hex}@example.test")

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[current_actor] = override_actor
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, role_context, organization_id
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def order_payload(external_id: str, payment_method: str = "COD") -> dict:
    return {
        "source": "TEST",
        "external_order_id": external_id,
        "customer_name": "Flow Customer",
        "customer_email": "customer@example.com",
        "shipping_address": {"city": "Pune"},
        "currency": "INR",
        "total_amount": "100.00",
        "payment_method": payment_method,
        "items": [{"sku": "SKU-1", "name": "Test Item", "quantity": 2, "unit_price": "50.00"}],
    }


async def create_order(client: httpx.AsyncClient, external_id: str, payment_method: str = "COD") -> dict:
    response = await client.post("/api/v1/orders", json=order_payload(external_id, payment_method))
    assert response.status_code == 201, response.text
    return response.json()


async def upload_bill(client: httpx.AsyncClient, order_id: str) -> httpx.Response:
    return await client.post(
        f"/api/v1/orders/{order_id}/bill",
        files={"file": ("invoice.pdf", b"%PDF-1.7\nflow test\n%%EOF", "application/pdf")},
    )


async def dispatch_prepaid(client: httpx.AsyncClient, order_id: str, role_context: dict[str, Role],
                           tracking_number: str) -> dict:
    confirmed = await client.post(f"/api/v1/orders/{order_id}/support", json={"action": "confirm"})
    assert confirmed.status_code == 200, confirmed.text
    bill = await upload_bill(client, order_id)
    assert bill.status_code == 200, bill.text
    role_context["role"] = Role.WAREHOUSE
    dispatched = await client.post(
        f"/api/v1/orders/{order_id}/dispatch",
        json={"dispatched": True, "courier_name": "Carrier A", "tracking_number": tracking_number},
    )
    assert dispatched.status_code == 200, dispatched.text
    return dispatched.json()


async def record_tracking(client: httpx.AsyncClient, shipment_id: str, status: str, occurred_at: str,
                          reason: str | None = None) -> httpx.Response:
    return await client.post(
        f"/api/v1/shipments/{shipment_id}/events",
        json={"raw_status": status, "normalized_status": status, "occurred_at": occurred_at,
              "reason": reason, "source": "MANUAL"},
    )


@pytest.mark.asyncio
async def test_cod_confirmation_booking_bill_dispatch_and_rto_flow(flow_api):
    client, roles, _ = flow_api
    created = await create_order(client, "COD-FLOW")
    order_id = created["id"]

    failed = await client.post(f"/api/v1/orders/{order_id}/support",
                               json={"action": "not_confirmed", "reason": "Call again"})
    assert failed.status_code == 200
    assert failed.json()["status"] == "PENDING_FOLLOW_UP"
    retry_failed = await client.post(f"/api/v1/orders/{order_id}/support",
                                     json={"action": "retry_failed", "reason": "No answer"})
    assert retry_failed.status_code == 200
    confirmed = await client.post(f"/api/v1/orders/{order_id}/support", json={"action": "retry_confirmed"})
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "PENDING_BOOKING"

    booking = await client.post(
        f"/api/v1/orders/{order_id}/support",
        json={"action": "booking_confirmed", "uniware_reference": "U-1",
              "shiprocket_reference": "S-1", "courier_name": "Carrier A", "tracking_number": "AWB-COD"},
    )
    assert booking.status_code == 200
    assert booking.json()["status"] == "BOOKED_PENDING_BILL"
    assert (await client.post(f"/api/v1/orders/{order_id}/support", json={"action": "bill_submitted"})).status_code == 409

    bill = await upload_bill(client, order_id)
    assert bill.status_code == 200
    assert bill.json()["bill_status"] == "PENDING_SUBMISSION"
    assert (await client.get(f"/api/v1/orders/{order_id}/bill")).content == b"%PDF-1.7\nflow test\n%%EOF"
    submitted = await client.post(f"/api/v1/orders/{order_id}/support", json={"action": "bill_submitted"})
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "READY_FOR_WAREHOUSE_HANDOFF"

    roles["role"] = Role.WAREHOUSE
    dispatched = await client.post(f"/api/v1/orders/{order_id}/dispatch", json={"dispatched": True})
    assert dispatched.status_code == 200
    shipment_id = (await client.get("/api/v1/shipments")).json()[0]["id"]
    assert (await client.get("/api/v1/shipments")).json()[0]["status"] == "PICKUP_PENDING"

    first = await record_tracking(client, shipment_id, "IN_TRANSIT", "2026-12-30T10:00:00Z")
    assert first.status_code == 201
    assert first.json()["status_applied"] is True
    duplicate = await record_tracking(client, shipment_id, "IN_TRANSIT", "2026-12-30T10:00:00Z")
    assert duplicate.json()["duplicate"] is True
    late = await record_tracking(client, shipment_id, "PICKED_UP", "2026-12-30T09:00:00Z")
    assert late.json()["status_applied"] is False
    out_for_delivery = await record_tracking(client, shipment_id, "OUT_FOR_DELIVERY", "2026-12-30T11:00:00Z")
    assert out_for_delivery.json()["current_status"] == "OUT_FOR_DELIVERY"
    late_delivery = await record_tracking(client, shipment_id, "DELIVERED", "2026-12-30T10:30:00Z")
    assert late_delivery.json()["status_applied"] is False
    rto_started = await record_tracking(client, shipment_id, "RTO_IN_TRANSIT", "2026-12-30T12:00:00Z")
    assert rto_started.json()["current_status"] == "RTO_IN_TRANSIT"
    missing_reason = await record_tracking(client, shipment_id, "RTO_DELIVERED", "2026-12-30T13:00:00Z")
    assert missing_reason.status_code == 422
    rto_delivered = await record_tracking(client, shipment_id, "RTO_DELIVERED",
                                          "2026-12-30T13:00:00Z", "Customer refused delivery")
    assert rto_delivered.json()["current_status"] == "RTO_DELIVERED"
    events = await client.get(f"/api/v1/shipments/{shipment_id}/events")
    assert events.status_code == 200
    assert len(events.json()) == 6
    timeline = await client.get(f"/api/v1/orders/{order_id}/timeline")
    assert any(event["action"] == "RTO_DELIVERED" for event in timeline.json())


@pytest.mark.asyncio
async def test_prepaid_bill_warehouse_tracking_and_dispatch_retry_flow(flow_api):
    client, roles, _ = flow_api
    created = await create_order(client, "PREPAID-FLOW", "PREPAID")
    order_id = created["id"]
    confirmed = await client.post(f"/api/v1/orders/{order_id}/support", json={"action": "confirm"})
    assert confirmed.json()["status"] == "PENDING_BILL_ATTACHMENT"
    assert confirmed.json()["payment_method"] == "PREPAID"

    invalid_bill = await client.post(
        f"/api/v1/orders/{order_id}/bill",
        files={"file": ("invoice.txt", b"not a PDF", "text/plain")},
    )
    assert invalid_bill.status_code == 422
    bill = await upload_bill(client, order_id)
    assert bill.json()["bill_status"] == "ATTACHED"
    assert bill.json()["status"] == "READY_FOR_WAREHOUSE_HANDOFF"

    roles["role"] = Role.SUPPORT
    forbidden = await client.post(
        f"/api/v1/orders/{order_id}/dispatch",
        json={"dispatched": True, "courier_name": "Carrier B", "tracking_number": "AWB-PRE"},
    )
    assert forbidden.status_code == 403
    roles["role"] = Role.WAREHOUSE
    no_reason = await client.post(f"/api/v1/orders/{order_id}/dispatch", json={"dispatched": False})
    assert no_reason.status_code == 409
    held = await client.post(f"/api/v1/orders/{order_id}/dispatch",
                             json={"dispatched": False, "reason": "Packing incomplete"})
    assert held.json()["status"] == "NOT_DISPATCHED"
    no_tracking = await client.post(f"/api/v1/orders/{order_id}/dispatch", json={"dispatched": True})
    assert no_tracking.status_code == 409
    dispatched = await client.post(
        f"/api/v1/orders/{order_id}/dispatch",
        json={"dispatched": True, "courier_name": "Carrier B", "tracking_number": "AWB-PRE"},
    )
    assert dispatched.status_code == 200
    assert dispatched.json()["status"] == "DISPATCHED"
    assert dispatched.json()["tracking_number"] == "AWB-PRE"

    shipment = (await client.get("/api/v1/shipments")).json()[0]
    assert shipment["status"] == "PICKUP_PENDING"
    event = await record_tracking(client, shipment["id"], "DELIVERED", "2026-12-30T13:00:00Z")
    assert event.json()["current_status"] == "DELIVERED"


@pytest.mark.asyncio
async def test_support_address_followup_cancellation_and_cod_conversion_flows(flow_api):
    client, _, _ = flow_api
    address_order = await create_order(client, "ADDRESS-FLOW")
    order_id = address_order["id"]
    address_issue = await client.post(f"/api/v1/orders/{order_id}/support",
                                      json={"action": "address_issue", "reason": "Missing apartment number"})
    assert address_issue.json()["status"] == "PENDING_FOLLOW_UP"
    unresolved = await client.post(f"/api/v1/orders/{order_id}/support",
                                   json={"action": "retry_failed", "reason": "Customer unreachable"})
    assert unresolved.json()["status"] == "PENDING_FOLLOW_UP"
    resolved = await client.post(f"/api/v1/orders/{order_id}/support", json={"action": "address_resolved"})
    assert resolved.json()["status"] == "PENDING_BOOKING"
    assert resolved.json()["support_status"] == "COD_CONFIRMED"
    assert (await client.post(f"/api/v1/orders/{order_id}/support",
                              json={"action": "convert_to_prepaid"})).status_code == 409

    conversion_order = await create_order(client, "CONVERSION-FLOW")
    converted = await client.post(f"/api/v1/orders/{conversion_order['id']}/support",
                                  json={"action": "convert_to_prepaid"})
    assert converted.status_code == 200
    assert converted.json()["payment_method"] == "PREPAID"
    assert converted.json()["status"] == "PENDING_BILL_ATTACHMENT"

    cancelled_order = await create_order(client, "CANCEL-FLOW")
    no_reason = await client.post(f"/api/v1/orders/{cancelled_order['id']}/support",
                                  json={"action": "cancel"})
    assert no_reason.status_code == 409
    cancelled = await client.post(f"/api/v1/orders/{cancelled_order['id']}/support",
                                  json={"action": "cancel", "reason": "Customer requested cancellation"})
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["support_status"] == "CANCELLED"


async def create_delivered_order(client: httpx.AsyncClient, roles: dict[str, Role],
                                 external_id: str) -> dict:
    order = await create_order(client, external_id, "PREPAID")
    dispatched = await dispatch_prepaid(client, order["id"], roles, f"AWB-{external_id}")
    roles["role"] = Role.WAREHOUSE
    shipment = (await client.get("/api/v1/shipments")).json()
    shipment_id = next(item["id"] for item in shipment if item["order_id"] == order["id"])
    delivered = await record_tracking(client, shipment_id, "DELIVERED", "2026-12-30T14:00:00Z")
    assert delivered.status_code == 201
    assert dispatched["status"] == "DISPATCHED"
    roles["role"] = Role.OWNER
    return order


async def open_return(client: httpx.AsyncClient, order: dict, quantity: int = 1) -> dict:
    response = await client.post("/api/v1/returns", json={
        "order_id": order["id"],
        "customer_reason": "Item arrived damaged",
        "items": [{"order_item_id": order["items"][0]["id"], "quantity": quantity, "reason": "Damaged"}],
    })
    return response


@pytest.mark.asyncio
async def test_return_reverse_inspection_refund_confirmation_and_failure_flows(flow_api):
    client, roles, _ = flow_api
    order = await create_delivered_order(client, roles, "RETURN-REFUND")
    created = await open_return(client, order, quantity=2)
    assert created.status_code == 201
    return_id = created.json()["id"]

    over_quantity = await open_return(client, order, quantity=1)
    assert over_quantity.status_code == 409
    approved = await client.post(f"/api/v1/returns/{return_id}/decision",
                                 json={"approved": True, "reason": "Eligible for return"})
    assert approved.json()["status"] == "APPROVED"
    reverse = await client.post(f"/api/v1/returns/{return_id}/reverse-shipment",
                                json={"courier_name": "Reverse Carrier", "tracking_number": "REV-1"})
    assert reverse.status_code == 201
    roles["role"] = Role.WAREHOUSE
    received = await client.post(f"/api/v1/returns/{return_id}/receive")
    assert received.json()["status"] == "RECEIVED"
    inspected = await client.post(f"/api/v1/returns/{return_id}/inspection",
                                   json={"outcome": "REFUND_APPROVED", "notes": "Item confirmed damaged"})
    assert inspected.json()["status"] == "REFUND_PENDING"
    roles["role"] = Role.OWNER
    invalid_amount = await client.post(f"/api/v1/returns/{return_id}/refunds",
                                       json={"amount": "150.00", "currency": "INR"})
    assert invalid_amount.status_code == 422
    refund = await client.post(f"/api/v1/returns/{return_id}/refunds",
                               json={"amount": "50.00", "currency": "INR"})
    assert refund.status_code == 201
    assert refund.json()["status"] == "PENDING"
    invalid_amount = await client.post(f"/api/v1/returns/{return_id}/refunds",
                                       json={"amount": "25.00", "currency": "INR"})
    assert invalid_amount.status_code == 409
    roles["role"] = Role.SUPPORT
    unauthorized = await client.post(f"/api/v1/refunds/{refund.json()['id']}/confirm",
                                     json={"transaction_reference": "TX-1"})
    assert unauthorized.status_code == 403
    roles["role"] = Role.ADMIN
    confirmed = await client.post(f"/api/v1/refunds/{refund.json()['id']}/confirm",
                                  json={"transaction_reference": "TX-1"})
    assert confirmed.json()["status"] == "COMPLETED"
    assert confirmed.json()["transaction_reference"] == "TX-1"
    assert (await client.get("/api/v1/returns")).json()[0]["status"] == "REFUND_COMPLETED"

    failure_order = await create_delivered_order(client, roles, "RETURN-REFUND-FAIL")
    failure_return = await open_return(client, failure_order)
    failure_return_id = failure_return.json()["id"]
    await client.post(f"/api/v1/returns/{failure_return_id}/decision",
                      json={"approved": True, "reason": "Eligible"})
    await client.post(f"/api/v1/returns/{failure_return_id}/reverse-shipment",
                      json={"courier_name": "Reverse Carrier", "tracking_number": "REV-2"})
    roles["role"] = Role.WAREHOUSE
    await client.post(f"/api/v1/returns/{failure_return_id}/receive")
    await client.post(f"/api/v1/returns/{failure_return_id}/inspection",
                      json={"outcome": "REFUND_APPROVED", "notes": "Refund due"})
    roles["role"] = Role.OWNER
    pending_refund = await client.post(f"/api/v1/returns/{failure_return_id}/refunds",
                                       json={"amount": "25.00", "currency": "INR"})
    roles["role"] = Role.ADMIN
    failed = await client.post(f"/api/v1/refunds/{pending_refund.json()['id']}/fail",
                               json={"failure_reason": "Payment provider rejected transaction"})
    assert failed.json()["status"] == "FAILED"


@pytest.mark.asyncio
async def test_return_rejection_inspection_and_exchange_fulfillment_flow(flow_api):
    client, roles, _ = flow_api
    undelivered = await create_order(client, "RETURN-BEFORE-DELIVERY", "PREPAID")
    blocked_return = await open_return(client, undelivered)
    assert blocked_return.status_code == 409

    order = await create_delivered_order(client, roles, "RETURN-EXCHANGE")
    request = await open_return(client, order)
    return_id = request.json()["id"]
    rejected = await client.post(f"/api/v1/returns/{return_id}/decision",
                                 json={"approved": False, "reason": "Outside return window"})
    assert rejected.json()["status"] == "REJECTED"
    assert (await client.post(f"/api/v1/returns/{return_id}/reverse-shipment",
                              json={"courier_name": "Reverse Carrier", "tracking_number": "REV-REJECT"})).status_code == 409

    exchange_order = await create_delivered_order(client, roles, "EXCHANGE-REPLACEMENT")
    second_request = await open_return(client, exchange_order)
    second_id = second_request.json()["id"]
    await client.post(f"/api/v1/returns/{second_id}/decision",
                      json={"approved": True, "reason": "Exchange approved"})
    await client.post(f"/api/v1/returns/{second_id}/reverse-shipment",
                      json={"courier_name": "Reverse Carrier", "tracking_number": "REV-EXCHANGE"})
    roles["role"] = Role.WAREHOUSE
    await client.post(f"/api/v1/returns/{second_id}/receive")
    inspection = await client.post(f"/api/v1/returns/{second_id}/inspection",
                                   json={"outcome": "EXCHANGE_APPROVED", "notes": "Replace item"})
    assert inspection.json()["status"] == "EXCHANGE_PENDING"

    roles["role"] = Role.OWNER
    replacement = await create_order(client, "EXCHANGE-NEW-ORDER", "PREPAID")
    exchange = await client.post(f"/api/v1/returns/{second_id}/exchanges",
                                 json={"replacement_order_id": replacement["id"], "notes": "Replacement item"})
    assert exchange.status_code == 201
    exchange_id = exchange.json()["id"]
    roles["role"] = Role.ADMIN
    premature = await client.post(f"/api/v1/exchanges/{exchange_id}/complete")
    assert premature.status_code == 409

    await create_delivered_order(client, roles, "EXCHANGE-DELIVERED-REPLACEMENT")
    roles["role"] = Role.OWNER
    replacement_dispatched = await client.post(
        f"/api/v1/orders/{replacement['id']}/support",
        json={"action": "confirm"},
    )
    assert replacement_dispatched.status_code == 200
    replacement_bill = await upload_bill(client, replacement["id"])
    assert replacement_bill.status_code == 200
    roles["role"] = Role.WAREHOUSE
    dispatched = await client.post(
        f"/api/v1/orders/{replacement['id']}/dispatch",
        json={"dispatched": True, "courier_name": "Carrier C", "tracking_number": "AWB-REPLACEMENT"},
    )
    assert dispatched.status_code == 200
    replacement_shipment = next(
        item for item in (await client.get("/api/v1/shipments")).json()
        if item["order_id"] == replacement["id"]
    )
    delivered = await record_tracking(client, replacement_shipment["id"], "DELIVERED", "2026-12-30T15:00:00Z")
    assert delivered.json()["current_status"] == "DELIVERED"
    roles["role"] = Role.ADMIN
    completed = await client.post(f"/api/v1/exchanges/{exchange_id}/complete")
    assert completed.json()["status"] == "COMPLETED"

    rejection_order = await create_delivered_order(client, roles, "RETURN-INSPECTION-REJECTED")
    inspection_request = await open_return(client, rejection_order)
    inspection_id = inspection_request.json()["id"]
    await client.post(f"/api/v1/returns/{inspection_id}/decision",
                      json={"approved": True, "reason": "Return approved"})
    await client.post(f"/api/v1/returns/{inspection_id}/reverse-shipment",
                      json={"courier_name": "Reverse Carrier", "tracking_number": "REV-INSPECT"})
    roles["role"] = Role.WAREHOUSE
    await client.post(f"/api/v1/returns/{inspection_id}/receive")
    inspection_rejected = await client.post(
        f"/api/v1/returns/{inspection_id}/inspection",
        json={"outcome": "REJECTED", "notes": "Item does not meet criteria"},
    )
    assert inspection_rejected.json()["status"] == "REJECTED"
