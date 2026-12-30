from datetime import timezone
from hashlib import sha256
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import Actor, current_actor
from app.api.schemas import DispatchRequest, OrderCreate, OrderResponse, SupportActionRequest, TrackingEventCreate
from app.db.models import AuditEvent, BillDocument, Order, OrderItem, Shipment, TrackingEvent
from app.db.session import get_db
from app.domain.workflow import (ADMIN_ROLES, SUPPORT_ROLES, WAREHOUSE_ROLES, BillStatus, OrderStatus,
                                 PaymentMethod, Role, ShipmentStatus, SupportStatus, can_advance_shipment, support_action, warehouse_dispatch)

router = APIRouter(tags=["orders"])
MAX_BILL_PDF_BYTES = 10 * 1024 * 1024


def validate_bill_pdf(filename: str | None, content: bytes) -> str:
    safe_name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not safe_name.lower().endswith(".pdf"):
        raise ValueError("Bill must be a PDF file")
    if len(content) > MAX_BILL_PDF_BYTES:
        raise ValueError("Bill PDF must be 10 MB or smaller")
    if not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF"):
        raise ValueError("Uploaded file is not a valid PDF document")
    return safe_name[:255]


async def _order(db: AsyncSession, organization_id: UUID, order_id: UUID, *, lock: bool = False) -> Order:
    query = select(Order).options(selectinload(Order.items), selectinload(Order.bill_document)).where(Order.id == order_id, Order.organization_id == organization_id)
    if lock:
        query = query.with_for_update()
    order = (await db.execute(query)).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


def _role(actor: Actor, allowed: set[Role]) -> None:
    if actor.role not in allowed:
        raise HTTPException(status_code=403, detail="You do not have permission for this action")


def _audit(db: AsyncSession, actor: Actor, order: Order, action: str, before: dict,
           reason: str | None = None, extra: dict | None = None) -> None:
    after = {"payment_method": order.payment_method, "support_status": order.support_status,
             "status": order.status, "bill_status": order.bill_status,
             "courier_name": order.courier_name, "tracking_number": order.tracking_number}
    after.update(extra or {})
    db.add(AuditEvent(organization_id=actor.organization_id, actor_user_id=actor.user_id,
                      entity_type="ORDER", entity_id=order.id, action=action,
                      reason=reason, changes={"before": before, "after": after}))


@router.post("/orders", response_model=OrderResponse, status_code=201)
async def create_order(payload: OrderCreate, actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> OrderResponse:
    _role(actor, SUPPORT_ROLES)
    order = Order(organization_id=actor.organization_id, source=payload.source.upper(),
                  external_order_id=payload.external_order_id, customer_name=payload.customer_name,
                  customer_email=str(payload.customer_email).lower() if payload.customer_email else None,
                  customer_phone=payload.customer_phone, shipping_address=payload.shipping_address,
                  currency=payload.currency, total_amount=payload.total_amount,
                  payment_method=payload.payment_method, items=[OrderItem(**item.model_dump()) for item in payload.items])
    db.add(order)
    try:
        await db.flush()
        _audit(db, actor, order, "ORDER_CREATED", {}, None)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Order source ID already exists in this organization")
    return await _order(db, actor.organization_id, order.id)


@router.get("/orders", response_model=list[OrderResponse])
async def list_orders(
    search: str | None = Query(default=None, max_length=160),
    payment_method: PaymentMethod | None = None,
    order_status: OrderStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db),
) -> list[OrderResponse]:
    query = select(Order).options(selectinload(Order.items), selectinload(Order.bill_document)).where(Order.organization_id == actor.organization_id)
    if payment_method:
        query = query.where(Order.payment_method == payment_method)
    if order_status:
        query = query.where(Order.status == order_status)
    if search:
        match = f"%{search.strip()}%"
        query = query.where(or_(Order.external_order_id.ilike(match), Order.customer_name.ilike(match),
                                Order.customer_email.ilike(match), Order.customer_phone.ilike(match), Order.tracking_number.ilike(match)))
    query = query.order_by(Order.created_at.desc()).limit(limit).offset(offset)
    return list((await db.execute(query)).scalars().all())


@router.get("/orders/{order_id}", response_model=OrderResponse)
async def get_order(order_id: UUID, actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> Order:
    return await _order(db, actor.organization_id, order_id)


@router.get("/orders/{order_id}/timeline")
async def order_timeline(order_id: UUID, actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _order(db, actor.organization_id, order_id)
    result = await db.execute(select(AuditEvent).where(AuditEvent.organization_id == actor.organization_id,
        AuditEvent.entity_type == "ORDER", AuditEvent.entity_id == order_id).order_by(AuditEvent.created_at))
    return [{"id": str(e.id), "action": e.action, "actor_user_id": str(e.actor_user_id) if e.actor_user_id else None,
             "reason": e.reason, "changes": e.changes, "created_at": e.created_at} for e in result.scalars()]


@router.post("/orders/{order_id}/support", response_model=OrderResponse)
async def support_order(order_id: UUID, payload: SupportActionRequest, actor: Actor = Depends(current_actor),
                        db: AsyncSession = Depends(get_db)) -> Order:
    _role(actor, SUPPORT_ROLES)
    order = await _order(db, actor.organization_id, order_id, lock=True)
    before = {"payment_method": order.payment_method, "support_status": order.support_status,
              "status": order.status, "bill_status": order.bill_status,
              "courier_name": order.courier_name, "tracking_number": order.tracking_number}
    action = payload.action
    try:
        if action in {"confirm", "retry_confirmed", "not_confirmed", "retry_failed", "address_issue", "address_resolved", "cancel", "convert_to_prepaid"}:
            support, status_value, bill = support_action(order, action, payload.reason)
            order.support_status, order.status, order.bill_status = support, status_value, bill
        elif action == "booking_confirmed":
            if PaymentMethod(order.payment_method) != PaymentMethod.COD or OrderStatus(order.status) != OrderStatus.PENDING_BOOKING:
                raise ValueError("Only confirmed COD orders pending booking can record a booking")
            required = [payload.uniware_reference, payload.shiprocket_reference, payload.courier_name, payload.tracking_number]
            if any(not value or not value.strip() for value in required):
                raise ValueError("Confirmed Uniware and Shiprocket references, courier, and tracking number are required")
            order.uniware_reference = payload.uniware_reference.strip()
            order.shiprocket_reference = payload.shiprocket_reference.strip()
            order.courier_name = payload.courier_name.strip()
            order.tracking_number = payload.tracking_number.strip()
            order.status = OrderStatus.BOOKED_PENDING_BILL
        elif action == "bill_submitted":
            if PaymentMethod(order.payment_method) != PaymentMethod.COD or BillStatus(order.bill_status) != BillStatus.PENDING_SUBMISSION:
                raise ValueError("Only COD bills awaiting submission can be submitted")
            if order.bill_document is None:
                raise ValueError("Upload the COD bill PDF before submitting it")
            order.bill_status = BillStatus.SUBMITTED
            order.status = OrderStatus.READY_FOR_WAREHOUSE_HANDOFF
        else:
            raise ValueError("Unsupported action")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    _audit(db, actor, order, action.upper(), before, payload.reason)
    await db.commit()
    return await _order(db, actor.organization_id, order_id)


@router.post("/orders/{order_id}/bill", response_model=OrderResponse)
async def upload_bill_pdf(
    order_id: UUID,
    file: UploadFile = File(...),
    bill_reference: str | None = Form(default=None, max_length=256),
    actor: Actor = Depends(current_actor),
    db: AsyncSession = Depends(get_db),
) -> Order:
    _role(actor, SUPPORT_ROLES)
    order = await _order(db, actor.organization_id, order_id, lock=True)
    method = PaymentMethod(order.payment_method)
    current_status = OrderStatus(order.status)
    expected_status = OrderStatus.PENDING_BILL_ATTACHMENT if method == PaymentMethod.PREPAID else OrderStatus.BOOKED_PENDING_BILL
    if current_status != expected_status:
        raise HTTPException(status_code=409, detail="This order is not waiting for a bill PDF")
    content = await file.read(MAX_BILL_PDF_BYTES + 1)
    try:
        filename = validate_bill_pdf(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    before = {"payment_method": order.payment_method, "support_status": order.support_status,
              "status": order.status, "bill_status": order.bill_status,
              "courier_name": order.courier_name, "tracking_number": order.tracking_number}
    document = order.bill_document
    if document is None:
        document = BillDocument(organization_id=actor.organization_id, order_id=order.id,
                                uploaded_by_user_id=actor.user_id)
        db.add(document)
        order.bill_document = document
    document.filename = filename
    document.content_type = "application/pdf"
    document.file_size = len(content)
    document.sha256 = sha256(content).hexdigest()
    document.content = content
    document.uploaded_by_user_id = actor.user_id
    order.bill_reference = (bill_reference or "").strip() or filename
    if method == PaymentMethod.PREPAID:
        order.bill_status = BillStatus.ATTACHED
        order.status = OrderStatus.READY_FOR_WAREHOUSE_HANDOFF
        action = "PREPAID_BILL_PDF_ATTACHED"
    else:
        order.bill_status = BillStatus.PENDING_SUBMISSION
        order.status = OrderStatus.PENDING_BILL_SUBMISSION
        action = "COD_BILL_PDF_GENERATED"
    _audit(db, actor, order, action, before, extra={"bill_document": {
        "filename": filename, "file_size": len(content), "sha256": document.sha256,
    }})
    await db.commit()
    return await _order(db, actor.organization_id, order_id)


@router.get("/orders/{order_id}/bill")
async def download_bill_pdf(order_id: UUID, actor: Actor = Depends(current_actor),
                            db: AsyncSession = Depends(get_db)) -> Response:
    order = await _order(db, actor.organization_id, order_id)
    document = order.bill_document
    if document is None:
        raise HTTPException(status_code=404, detail="Bill PDF not found")
    safe_filename = document.filename.replace('"', "")
    return Response(content=document.content, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="{safe_filename}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })


@router.post("/orders/{order_id}/dispatch", response_model=OrderResponse)
async def dispatch_order(order_id: UUID, payload: DispatchRequest, actor: Actor = Depends(current_actor),
                         db: AsyncSession = Depends(get_db)) -> Order:
    _role(actor, WAREHOUSE_ROLES)
    order = await _order(db, actor.organization_id, order_id, lock=True)
    before = {"payment_method": order.payment_method, "support_status": order.support_status,
              "status": order.status, "bill_status": order.bill_status,
              "courier_name": order.courier_name, "tracking_number": order.tracking_number}
    try:
        if payload.dispatched and order.bill_document is None:
            raise ValueError("A bill PDF must be attached before warehouse dispatch")
        new_status, shipment_status = warehouse_dispatch(order, payload.dispatched, payload.reason,
                                                           payload.courier_name, payload.tracking_number)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    order.status = new_status
    if payload.dispatched:
        db.add(Shipment(organization_id=actor.organization_id, order_id=order.id,
                        courier_name=order.courier_name, tracking_number=order.tracking_number,
                        status=shipment_status))
    _audit(db, actor, order, "DISPATCHED" if payload.dispatched else "NOT_DISPATCHED", before, payload.reason)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Tracking number is already assigned to another shipment")
    return await _order(db, actor.organization_id, order_id)


@router.get("/shipments")
async def list_shipments(actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db),
                         limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0)) -> list[dict]:
    result = await db.execute(select(Shipment, Order).join(Order, Order.id == Shipment.order_id)
        .where(Shipment.organization_id == actor.organization_id).order_by(Shipment.created_at.desc()).limit(limit).offset(offset))
    return [{"id": str(shipment.id), "order_id": str(order.id), "external_order_id": order.external_order_id,
             "payment_method": order.payment_method, "courier_name": shipment.courier_name,
             "tracking_number": shipment.tracking_number, "status": shipment.status,
             "created_at": shipment.created_at} for shipment, order in result]


@router.get("/shipments/{shipment_id}/events")
async def shipment_events(shipment_id: UUID, actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> list[dict]:
    shipment = (await db.execute(select(Shipment).where(Shipment.id == shipment_id,
        Shipment.organization_id == actor.organization_id))).scalar_one_or_none()
    if shipment is None:
        raise HTTPException(status_code=404, detail="Shipment not found")
    result = await db.execute(select(TrackingEvent).where(TrackingEvent.organization_id == actor.organization_id,
        TrackingEvent.shipment_id == shipment.id).order_by(TrackingEvent.occurred_at))
    return [{"id": str(event.id), "raw_status": event.raw_status, "normalized_status": event.normalized_status,
             "location": event.location, "reason": event.reason, "source": event.source,
             "occurred_at": event.occurred_at, "received_at": event.received_at} for event in result.scalars()]


@router.post("/shipments/{shipment_id}/events", status_code=201)
async def add_tracking_event(shipment_id: UUID, payload: TrackingEventCreate,
                             actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> dict:
    _role(actor, WAREHOUSE_ROLES)
    shipment = (await db.execute(select(Shipment).where(Shipment.id == shipment_id,
        Shipment.organization_id == actor.organization_id).with_for_update())).scalar_one_or_none()
    if shipment is None:
        raise HTTPException(status_code=404, detail="Shipment not found")
    fingerprint = sha256("|".join([str(shipment.id), payload.raw_status.strip().upper(), payload.normalized_status,
        payload.occurred_at.isoformat(), payload.location or ""]).encode()).hexdigest()
    duplicate = (await db.execute(select(TrackingEvent).where(TrackingEvent.shipment_id == shipment.id,
        TrackingEvent.fingerprint == fingerprint))).scalar_one_or_none()
    if duplicate is not None:
        return {"id": str(duplicate.id), "duplicate": True, "status_applied": False, "current_status": shipment.status}
    if payload.normalized_status == ShipmentStatus.RTO_DELIVERED and not (payload.reason and payload.reason.strip()):
        raise HTTPException(status_code=422, detail="RTO delivered requires a reason")
    latest = (await db.execute(select(func.max(TrackingEvent.occurred_at)).where(
        TrackingEvent.shipment_id == shipment.id, TrackingEvent.organization_id == actor.organization_id))).scalar_one_or_none()
    if latest is not None and latest.tzinfo is None:
        latest = latest.replace(tzinfo=timezone.utc)
    event = TrackingEvent(organization_id=actor.organization_id, shipment_id=shipment.id, fingerprint=fingerprint,
        raw_status=payload.raw_status.strip(), normalized_status=payload.normalized_status,
        location=payload.location, reason=payload.reason, source=payload.source,
        occurred_at=payload.occurred_at, raw_payload=payload.raw_payload)
    db.add(event)
    applied = False
    if payload.normalized_status != "UNKNOWN" and (latest is None or payload.occurred_at >= latest):
        if payload.normalized_status == shipment.status or can_advance_shipment(shipment.status, payload.normalized_status):
            before = {"shipment_status": shipment.status}
            shipment.status = payload.normalized_status
            applied = True
            if payload.normalized_status == ShipmentStatus.RTO_DELIVERED:
                order = await _order(db, actor.organization_id, shipment.order_id, lock=True)
                _audit(db, actor, order, "RTO_DELIVERED", {"shipment_status": before["shipment_status"]}, payload.reason)
    current_status = shipment.status
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return {"idempotent": True, "duplicate": True, "status_applied": False, "current_status": current_status}
    return {"id": str(event.id), "duplicate": False, "status_applied": applied, "current_status": shipment.status}


@router.get("/dashboard/summary")
async def dashboard_summary(actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db)) -> dict:
    order_result = await db.execute(select(Order.status, func.count()).where(
        Order.organization_id == actor.organization_id).group_by(Order.status))
    payment_result = await db.execute(select(Order.payment_method, func.count()).where(
        Order.organization_id == actor.organization_id).group_by(Order.payment_method))
    shipment_result = await db.execute(select(Shipment.status, func.count()).where(
        Shipment.organization_id == actor.organization_id).group_by(Shipment.status))
    by_status = {status: count for status, count in order_result}
    by_payment = {method: count for method, count in payment_result}
    by_shipment = {status: count for status, count in shipment_result}
    return {"total_orders": sum(by_status.values()), "cod_orders": by_payment.get("COD", 0),
            "prepaid_orders": by_payment.get("PREPAID", 0), "orders_by_status": by_status,
            "shipments_by_status": by_shipment}

