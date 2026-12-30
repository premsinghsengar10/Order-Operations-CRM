from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Actor, current_actor
from app.db.models import AuditEvent, Order, ReturnRequest, Shipment, TrackingEvent, User
from app.db.session import get_db

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _window(start: date, end: date) -> tuple[datetime, datetime]:
    if end < start:
        raise ValueError("end_date cannot be before start_date")
    return datetime.combine(start, time.min, timezone.utc), datetime.combine(end + timedelta(days=1), time.min, timezone.utc)


@router.get("/summary")
async def analytics_summary(
    start_date: date = Query(alias="from", description="Inclusive cohort start date"),
    end_date: date = Query(alias="to", description="Inclusive cohort end date"),
    actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        start, end = _window(start_date, end_date)
    except ValueError as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=str(exc))
    cohort = Order.organization_id == actor.organization_id, Order.created_at >= start, Order.created_at < end
    counts = (await db.execute(select(Order.status, func.count()).where(*cohort).group_by(Order.status))).all()
    payments = (await db.execute(select(Order.payment_method, func.count()).where(*cohort).group_by(Order.payment_method))).all()
    by_status = {str(status): count for status, count in counts}
    by_payment = {str(method): count for method, count in payments}
    total = sum(by_status.values())
    confirmed = by_status.get("COD_CONFIRMED", 0) + by_status.get("PREPAID_CONFIRMED", 0) + sum(
        count for status, count in counts if status in {"PENDING_BOOKING", "BOOKED_PENDING_BILL", "PENDING_BILL_SUBMISSION", "PENDING_BILL_ATTACHMENT", "READY_FOR_WAREHOUSE_HANDOFF", "NOT_DISPATCHED", "DISPATCHED"})
    cancelled = by_status.get("CANCELLED", 0)
    conversion_count = (await db.execute(select(func.count()).select_from(AuditEvent).join(
        Order, AuditEvent.entity_id == Order.id).where(AuditEvent.organization_id == actor.organization_id,
        AuditEvent.entity_type == "ORDER", AuditEvent.action == "CONVERT_TO_PREPAID",
        Order.created_at >= start, Order.created_at < end))).scalar_one()
    shipments = (await db.execute(select(Shipment.status, func.count()).join(Order, Order.id == Shipment.order_id)
        .where(Shipment.organization_id == actor.organization_id, Order.created_at >= start, Order.created_at < end)
        .group_by(Shipment.status))).all()
    shipment_counts = {str(status): count for status, count in shipments}
    shipment_total = sum(shipment_counts.values())
    delivered = shipment_counts.get("DELIVERED", 0)
    rto = shipment_counts.get("RTO_IN_TRANSIT", 0) + shipment_counts.get("RTO_DELIVERED", 0)
    return_counts = (await db.execute(select(ReturnRequest.status, func.count()).join(
        Order, ReturnRequest.order_id == Order.id).where(ReturnRequest.organization_id == actor.organization_id,
        Order.created_at >= start, Order.created_at < end).group_by(ReturnRequest.status))).all()
    pending_bills = by_status.get("PENDING_BILL_ATTACHMENT", 0) + by_status.get("PENDING_BILL_SUBMISSION", 0)
    return {"cohort": {"from": start_date.isoformat(), "to": end_date.isoformat(), "basis": "order_created_at"},
        "orders": {"total": total, "cod": by_payment.get("COD", 0), "prepaid": by_payment.get("PREPAID", 0),
                   "by_status": by_status, "confirmed": confirmed, "confirmation_rate": round(confirmed / total, 4) if total else 0,
                   "cancelled": cancelled, "cancellation_rate": round(cancelled / total, 4) if total else 0,
                   "cod_to_prepaid_conversions": conversion_count,
                   "cod_to_prepaid_conversion_rate": round(conversion_count / by_payment.get("COD", 0), 4) if by_payment.get("COD", 0) else 0},
        "billing": {"pending_attachment_or_submission": pending_bills},
        "shipments": {"total": shipment_total, "by_status": shipment_counts, "delivered": delivered,
                      "delivery_success_rate": round(delivered / shipment_total, 4) if shipment_total else 0,
                      "rto": rto, "rto_rate": round(rto / shipment_total, 4) if shipment_total else 0},
        "returns": {str(status): count for status, count in return_counts}}


@router.get("/daily-orders")
async def daily_orders(
    start_date: date = Query(alias="from"), end_date: date = Query(alias="to"),
    actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db),
) -> list[dict]:
    try:
        start, end = _window(start_date, end_date)
    except ValueError as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=str(exc))
    result = await db.execute(select(func.date(Order.created_at).label("day"), Order.payment_method,
        func.count().label("count")).where(Order.organization_id == actor.organization_id,
        Order.created_at >= start, Order.created_at < end).group_by("day", Order.payment_method).order_by("day"))
    days: dict[str, dict] = {}
    for day, method, count in result:
        key = day.isoformat()
        days.setdefault(key, {"date": key, "total": 0, "cod": 0, "prepaid": 0})
        days[key]["total"] += count
        days[key]["cod" if method == "COD" else "prepaid"] += count
    return list(days.values())


@router.get("/couriers")
async def courier_performance(
    start_date: date = Query(alias="from"), end_date: date = Query(alias="to"),
    actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db),
) -> list[dict]:
    try:
        start, end = _window(start_date, end_date)
    except ValueError as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=str(exc))
    result = await db.execute(select(Shipment.courier_name, func.count(),
        func.sum(case((Shipment.status == "DELIVERED", 1), else_=0)),
        func.sum(case((Shipment.status.in_(["RTO_IN_TRANSIT", "RTO_DELIVERED"]), 1), else_=0)))
        .join(Order, Order.id == Shipment.order_id).where(Shipment.organization_id == actor.organization_id,
        Order.created_at >= start, Order.created_at < end).group_by(Shipment.courier_name).order_by(Shipment.courier_name))
    return [{"courier": courier, "shipments": total, "delivered": delivered or 0, "rto": rto or 0,
             "delivery_success_rate": round((delivered or 0) / total, 4) if total else 0,
             "rto_rate": round((rto or 0) / total, 4) if total else 0}
            for courier, total, delivered, rto in result]


@router.get("/team")
async def team_performance(
    start_date: date = Query(alias="from"), end_date: date = Query(alias="to"),
    actor: Actor = Depends(current_actor), db: AsyncSession = Depends(get_db),
) -> list[dict]:
    try:
        start, end = _window(start_date, end_date)
    except ValueError as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=str(exc))
    result = await db.execute(select(AuditEvent.actor_user_id, User.full_name, AuditEvent.action,
        func.count()).join(User, User.id == AuditEvent.actor_user_id).where(
        AuditEvent.organization_id == actor.organization_id, AuditEvent.created_at >= start,
        AuditEvent.created_at < end).group_by(AuditEvent.actor_user_id, User.full_name, AuditEvent.action)
        .order_by(User.full_name, AuditEvent.action))
    return [{"user_id": str(user_id), "user_name": full_name, "action": action, "count": count}
            for user_id, full_name, action, count in result]

