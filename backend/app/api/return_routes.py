from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import Actor, current_actor
from app.api.order_routes import _audit, _role
from app.api.schemas import (ExchangeCreate, InspectionCreate, RefundConfirmation, RefundCreate,
                             RefundFailure, ReturnCreate, ReturnDecision, ReverseShipmentCreate)
from app.db.models import (AuditEvent, ExchangeRecord, Order, OrderItem, RefundRecord, ReturnInspection,
                           ReturnItem, ReturnRequest, ReverseShipment, Shipment)
from app.db.session import get_db
from app.domain.workflow import ADMIN_ROLES, SUPPORT_ROLES, WAREHOUSE_ROLES, Role

router = APIRouter(tags=["returns and reverse logistics"])

ACTIVE_RETURN_STATES = {"REQUESTED", "APPROVED", "REVERSE_IN_TRANSIT", "RECEIVED", "INSPECTED", "REFUND_PENDING", "EXCHANGE_PENDING", "REFUND_COMPLETED", "EXCHANGE_COMPLETED"}


def _return_view(item: ReturnRequest) -> dict:
    return {"id": item.id, "order_id": item.order_id, "customer_reason": item.customer_reason,
            "decision_reason": item.decision_reason, "inspection_outcome": item.inspection_outcome,
            "status": item.status, "created_at": item.created_at,
            "items": [{"id": line.id, "order_item_id": line.order_item_id, "product_name": line.product_name,
                       "sku": line.sku, "quantity": line.quantity, "reason": line.reason} for line in item.items]}


async def _get_return(db: AsyncSession, organization_id: UUID, return_id: UUID, *, lock: bool = False) -> ReturnRequest:
    query = select(ReturnRequest).options(selectinload(ReturnRequest.items)).where(
        ReturnRequest.id == return_id, ReturnRequest.organization_id == organization_id)
    if lock:
        query = query.with_for_update()
    item = (await db.execute(query)).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Return request not found")
    return item


def _return_audit(db: AsyncSession, actor: Actor, item: ReturnRequest, action: str, before: str, reason: str | None) -> None:
    db.add(AuditEvent(organization_id=actor.organization_id, actor_user_id=actor.user_id,
        entity_type="RETURN", entity_id=item.id, action=action,
        reason=reason, changes={"before": {"status": before}, "after": {"status": item.status}}))


@router.get("/returns")
async def list_returns(actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db),
                       status_filter: str | None = Query(default=None, alias="status"),
                       limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0)) -> list[dict]:
    query = select(ReturnRequest).options(selectinload(ReturnRequest.items)).where(ReturnRequest.organization_id == actor.organization_id)
    if status_filter:
        query = query.where(ReturnRequest.status == status_filter.upper())
    query = query.order_by(ReturnRequest.created_at.desc()).limit(limit).offset(offset)
    return [_return_view(item) for item in (await db.execute(query)).scalars().all()]


@router.post("/returns", status_code=201)
async def create_return(payload: ReturnCreate, actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, SUPPORT_ROLES)
    order = (await db.execute(select(Order).options(selectinload(Order.items)).where(
        Order.id == payload.order_id, Order.organization_id == actor.organization_id).with_for_update())).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    delivered = (await db.execute(select(Shipment.id).where(Shipment.organization_id == actor.organization_id,
        Shipment.order_id == order.id, Shipment.status == "DELIVERED").limit(1))).scalar_one_or_none()
    if delivered is None:
        raise HTTPException(status_code=409, detail="A return can be opened only after a delivered shipment")
    order_items = {line.id: line for line in order.items}
    if any(line.order_item_id not in order_items for line in payload.items):
        raise HTTPException(status_code=422, detail="Every return item must belong to this order")
    existing = await db.execute(select(ReturnItem.order_item_id, func.sum(ReturnItem.quantity))
        .join(ReturnRequest, ReturnRequest.id == ReturnItem.return_request_id)
        .where(ReturnRequest.organization_id == actor.organization_id, ReturnRequest.order_id == order.id,
               ReturnRequest.status.in_(ACTIVE_RETURN_STATES))
        .group_by(ReturnItem.order_item_id))
    returned = {item_id: int(quantity) for item_id, quantity in existing}
    for requested in payload.items:
        available = order_items[requested.order_item_id].quantity - returned.get(requested.order_item_id, 0)
        if requested.quantity > available:
            raise HTTPException(status_code=409, detail=f"Return quantity exceeds available quantity for {order_items[requested.order_item_id].name}")
    new_return = ReturnRequest(organization_id=actor.organization_id, order_id=order.id,
        requested_by_user_id=actor.user_id, customer_reason=payload.customer_reason.strip(),
        items=[ReturnItem(order_item_id=entry.order_item_id, product_name=order_items[entry.order_item_id].name,
                          sku=order_items[entry.order_item_id].sku, quantity=entry.quantity, reason=entry.reason.strip()) for entry in payload.items])
    db.add(new_return)
    await db.flush()
    db.add(AuditEvent(organization_id=actor.organization_id, actor_user_id=actor.user_id, entity_type="RETURN",
        entity_id=new_return.id, action="RETURN_REQUESTED", changes={"status": "REQUESTED"}, reason=payload.customer_reason))
    await db.commit()
    return _return_view(await _get_return(db, actor.organization_id, new_return.id))


@router.post("/returns/{return_id}/decision")
async def decide_return(return_id: UUID, payload: ReturnDecision, actor: Actor = Depends(current_actor),
                        db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, SUPPORT_ROLES)
    item = await _get_return(db, actor.organization_id, return_id, lock=True)
    if item.status != "REQUESTED":
        raise HTTPException(status_code=409, detail="Only a requested return can be reviewed")
    item.status = "APPROVED" if payload.approved else "REJECTED"
    item.decision_reason = payload.reason.strip()
    _return_audit(db, actor, item, "RETURN_APPROVED" if payload.approved else "RETURN_REJECTED", "REQUESTED", payload.reason)
    await db.commit()
    return _return_view(await _get_return(db, actor.organization_id, item.id))


@router.post("/returns/{return_id}/reverse-shipment", status_code=201)
async def create_reverse_shipment(return_id: UUID, payload: ReverseShipmentCreate,
                                  actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, SUPPORT_ROLES)
    item = await _get_return(db, actor.organization_id, return_id, lock=True)
    if item.status != "APPROVED":
        raise HTTPException(status_code=409, detail="Return must be approved before reverse shipment creation")
    shipment = ReverseShipment(organization_id=actor.organization_id, return_request_id=item.id,
        courier_name=payload.courier_name.strip(), tracking_number=payload.tracking_number.strip(), status="IN_TRANSIT")
    db.add(shipment)
    item.status = "REVERSE_IN_TRANSIT"
    _return_audit(db, actor, item, "REVERSE_SHIPMENT_CREATED", "APPROVED", None)
    await db.commit()
    return {"id": str(shipment.id), "return_request_id": str(item.id), "courier_name": shipment.courier_name,
            "tracking_number": shipment.tracking_number, "status": shipment.status}


@router.post("/returns/{return_id}/receive")
async def receive_return(return_id: UUID, actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, WAREHOUSE_ROLES)
    item = await _get_return(db, actor.organization_id, return_id, lock=True)
    if item.status != "REVERSE_IN_TRANSIT":
        raise HTTPException(status_code=409, detail="Return must have a reverse shipment in transit")
    reverse = (await db.execute(select(ReverseShipment).where(ReverseShipment.organization_id == actor.organization_id,
        ReverseShipment.return_request_id == item.id).with_for_update())).scalar_one_or_none()
    if reverse is None:
        raise HTTPException(status_code=409, detail="Reverse shipment record is missing")
    reverse.status = "RECEIVED"
    reverse.received_at = datetime.now(timezone.utc)
    item.status = "RECEIVED"
    _return_audit(db, actor, item, "RETURN_RECEIVED", "REVERSE_IN_TRANSIT", None)
    await db.commit()
    return _return_view(await _get_return(db, actor.organization_id, item.id))


@router.post("/returns/{return_id}/inspection")
async def inspect_return(return_id: UUID, payload: InspectionCreate, actor: Actor = Depends(current_actor),
                         db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, WAREHOUSE_ROLES)
    item = await _get_return(db, actor.organization_id, return_id, lock=True)
    if item.status != "RECEIVED":
        raise HTTPException(status_code=409, detail="Returned goods must be received before inspection")
    item.inspection_outcome = payload.outcome
    item.status = "REJECTED" if payload.outcome == "REJECTED" else "REFUND_PENDING" if payload.outcome == "REFUND_APPROVED" else "EXCHANGE_PENDING"
    item.decision_reason = payload.notes.strip()
    db.add(ReturnInspection(organization_id=actor.organization_id, return_request_id=item.id,
        inspector_user_id=actor.user_id, outcome=payload.outcome, notes=payload.notes.strip()))
    _return_audit(db, actor, item, "RETURN_INSPECTED", "RECEIVED", payload.notes)
    await db.commit()
    return _return_view(await _get_return(db, actor.organization_id, item.id))


@router.post("/returns/{return_id}/refunds", status_code=201)
async def create_refund(return_id: UUID, payload: RefundCreate, actor: Actor = Depends(current_actor),
                        db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, SUPPORT_ROLES)
    item = await _get_return(db, actor.organization_id, return_id, lock=True)
    if item.status != "REFUND_PENDING":
        raise HTTPException(status_code=409, detail="Inspection must approve a refund first")
    existing = (await db.execute(select(RefundRecord).where(RefundRecord.organization_id == actor.organization_id,
        RefundRecord.return_request_id == item.id, RefundRecord.status.in_(["PENDING", "PROCESSING", "COMPLETED"])))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="An active or completed refund record already exists")
    order = (await db.execute(select(Order).where(Order.organization_id == actor.organization_id, Order.id == item.order_id))).scalar_one()
    if payload.currency != order.currency or payload.amount > order.total_amount:
        raise HTTPException(status_code=422, detail="Refund currency must match and amount cannot exceed order total")
    refund = RefundRecord(organization_id=actor.organization_id, return_request_id=item.id,
        amount=payload.amount, currency=payload.currency, status="PENDING")
    db.add(refund)
    _return_audit(db, actor, item, "REFUND_RECORDED_PENDING", "REFUND_PENDING", None)
    await db.commit()
    return {"id": str(refund.id), "return_request_id": str(item.id), "amount": str(refund.amount),
            "currency": refund.currency, "status": refund.status}


@router.post("/refunds/{refund_id}/confirm")
async def confirm_refund(refund_id: UUID, payload: RefundConfirmation, actor: Actor = Depends(current_actor),
                         db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, ADMIN_ROLES)
    refund = (await db.execute(select(RefundRecord).where(RefundRecord.id == refund_id,
        RefundRecord.organization_id == actor.organization_id).with_for_update())).scalar_one_or_none()
    if refund is None:
        raise HTTPException(status_code=404, detail="Refund record not found")
    if refund.status not in {"PENDING", "PROCESSING"}:
        raise HTTPException(status_code=409, detail="Refund is not awaiting confirmation")
    refund.status = "COMPLETED"
    refund.transaction_reference = payload.transaction_reference.strip()
    refund.confirmed_at = datetime.now(timezone.utc)
    item = await _get_return(db, actor.organization_id, refund.return_request_id, lock=True)
    item.status = "REFUND_COMPLETED"
    _return_audit(db, actor, item, "REFUND_COMPLETED", "REFUND_PENDING", payload.transaction_reference)
    await db.commit()
    return {"id": str(refund.id), "status": refund.status, "transaction_reference": refund.transaction_reference,
            "confirmed_at": refund.confirmed_at}


@router.post("/refunds/{refund_id}/fail")
async def fail_refund(refund_id: UUID, payload: RefundFailure, actor: Actor = Depends(current_actor),
                      db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, ADMIN_ROLES)
    refund = (await db.execute(select(RefundRecord).where(RefundRecord.id == refund_id,
        RefundRecord.organization_id == actor.organization_id).with_for_update())).scalar_one_or_none()
    if refund is None:
        raise HTTPException(status_code=404, detail="Refund record not found")
    if refund.status not in {"PENDING", "PROCESSING"}:
        raise HTTPException(status_code=409, detail="Refund is not awaiting processing")
    refund.status = "FAILED"
    refund.failure_reason = payload.failure_reason.strip()
    await db.commit()
    return {"id": str(refund.id), "status": refund.status, "failure_reason": refund.failure_reason}


@router.post("/returns/{return_id}/exchanges", status_code=201)
async def create_exchange(return_id: UUID, payload: ExchangeCreate, actor: Actor = Depends(current_actor),
                          db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, SUPPORT_ROLES)
    item = await _get_return(db, actor.organization_id, return_id, lock=True)
    if item.status != "EXCHANGE_PENDING":
        raise HTTPException(status_code=409, detail="Inspection must approve an exchange first")
    replacement = (await db.execute(select(Order).where(Order.id == payload.replacement_order_id,
        Order.organization_id == actor.organization_id))).scalar_one_or_none()
    if replacement is None:
        raise HTTPException(status_code=404, detail="Replacement order not found in this organization")
    existing = (await db.execute(select(ExchangeRecord).where(ExchangeRecord.organization_id == actor.organization_id,
        ExchangeRecord.return_request_id == item.id))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="An exchange record already exists")
    exchange = ExchangeRecord(organization_id=actor.organization_id, return_request_id=item.id,
        replacement_order_id=replacement.id, status="PENDING_FULFILLMENT", notes=payload.notes)
    db.add(exchange)
    await db.commit()
    return {"id": str(exchange.id), "return_request_id": str(item.id),
            "replacement_order_id": str(replacement.id), "status": exchange.status}


@router.post("/exchanges/{exchange_id}/complete")
async def complete_exchange(exchange_id: UUID, actor: Actor = Depends(current_actor),
                            db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, ADMIN_ROLES)
    exchange = (await db.execute(select(ExchangeRecord).where(ExchangeRecord.id == exchange_id,
        ExchangeRecord.organization_id == actor.organization_id).with_for_update())).scalar_one_or_none()
    if exchange is None:
        raise HTTPException(status_code=404, detail="Exchange record not found")
    if exchange.status != "PENDING_FULFILLMENT" or exchange.replacement_order_id is None:
        raise HTTPException(status_code=409, detail="Exchange is not awaiting replacement fulfillment")
    delivered = (await db.execute(select(Shipment.id).join(Order, Order.id == Shipment.order_id).where(
        Shipment.organization_id == actor.organization_id, Shipment.order_id == exchange.replacement_order_id,
        Shipment.status == "DELIVERED").limit(1))).scalar_one_or_none()
    if delivered is None:
        raise HTTPException(status_code=409, detail="Replacement shipment must be delivered before exchange completion")
    exchange.status = "COMPLETED"
    item = await _get_return(db, actor.organization_id, exchange.return_request_id, lock=True)
    item.status = "EXCHANGE_COMPLETED"
    _return_audit(db, actor, item, "EXCHANGE_COMPLETED", "EXCHANGE_PENDING", None)
    await db.commit()
    return {"id": str(exchange.id), "status": exchange.status}

