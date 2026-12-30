from enum import StrEnum


class PaymentMethod(StrEnum):
    COD = "COD"
    PREPAID = "PREPAID"


class Role(StrEnum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    SUPPORT = "SUPPORT"
    WAREHOUSE = "WAREHOUSE"
    VIEWER = "VIEWER"


class SupportStatus(StrEnum):
    YET_TO_BOOK = "YET_TO_BOOK"
    NOT_CONFIRMED = "NOT_CONFIRMED"
    ADDRESS_FOLLOW_UP = "ADDRESS_FOLLOW_UP"
    COD_CONFIRMED = "COD_CONFIRMED"
    PREPAID_CONFIRMED = "PREPAID_CONFIRMED"
    CANCELLED = "CANCELLED"


class BillStatus(StrEnum):
    NOT_GENERATED = "NOT_GENERATED"
    PENDING_ATTACHMENT = "PENDING_ATTACHMENT"
    ATTACHED = "ATTACHED"
    PENDING_SUBMISSION = "PENDING_SUBMISSION"
    SUBMITTED = "SUBMITTED"


class OrderStatus(StrEnum):
    YET_TO_BOOK = "YET_TO_BOOK"
    PENDING_FOLLOW_UP = "PENDING_FOLLOW_UP"
    PENDING_BOOKING = "PENDING_BOOKING"
    BOOKED_PENDING_BILL = "BOOKED_PENDING_BILL"
    PENDING_BILL_ATTACHMENT = "PENDING_BILL_ATTACHMENT"
    PENDING_BILL_SUBMISSION = "PENDING_BILL_SUBMISSION"
    READY_FOR_WAREHOUSE_HANDOFF = "READY_FOR_WAREHOUSE_HANDOFF"
    NOT_DISPATCHED = "NOT_DISPATCHED"
    DISPATCHED = "DISPATCHED"
    CANCELLED = "CANCELLED"


class ShipmentStatus(StrEnum):
    PICKUP_PENDING = "PICKUP_PENDING"
    PICKED_UP = "PICKED_UP"
    IN_TRANSIT = "IN_TRANSIT"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    RTO_IN_TRANSIT = "RTO_IN_TRANSIT"
    RTO_DELIVERED = "RTO_DELIVERED"
    EXCEPTION = "EXCEPTION"


SHIPMENT_TRANSITIONS = {
    ShipmentStatus.PICKUP_PENDING: {ShipmentStatus.PICKED_UP, ShipmentStatus.IN_TRANSIT, ShipmentStatus.OUT_FOR_DELIVERY, ShipmentStatus.DELIVERED, ShipmentStatus.RTO_IN_TRANSIT, ShipmentStatus.EXCEPTION},
    ShipmentStatus.PICKED_UP: {ShipmentStatus.IN_TRANSIT, ShipmentStatus.OUT_FOR_DELIVERY, ShipmentStatus.DELIVERED, ShipmentStatus.RTO_IN_TRANSIT, ShipmentStatus.EXCEPTION},
    ShipmentStatus.IN_TRANSIT: {ShipmentStatus.OUT_FOR_DELIVERY, ShipmentStatus.DELIVERED, ShipmentStatus.RTO_IN_TRANSIT, ShipmentStatus.EXCEPTION},
    ShipmentStatus.OUT_FOR_DELIVERY: {ShipmentStatus.DELIVERED, ShipmentStatus.RTO_IN_TRANSIT, ShipmentStatus.EXCEPTION},
    ShipmentStatus.EXCEPTION: {ShipmentStatus.PICKUP_PENDING, ShipmentStatus.PICKED_UP, ShipmentStatus.IN_TRANSIT, ShipmentStatus.OUT_FOR_DELIVERY, ShipmentStatus.DELIVERED, ShipmentStatus.RTO_IN_TRANSIT},
    ShipmentStatus.RTO_IN_TRANSIT: {ShipmentStatus.RTO_DELIVERED},
    ShipmentStatus.DELIVERED: set(),
    ShipmentStatus.RTO_DELIVERED: set(),
}


def can_advance_shipment(current: str, incoming: str) -> bool:
    return ShipmentStatus(incoming) in SHIPMENT_TRANSITIONS[ShipmentStatus(current)]


SUPPORT_ROLES = {Role.OWNER, Role.ADMIN, Role.SUPPORT}
WAREHOUSE_ROLES = {Role.OWNER, Role.ADMIN, Role.WAREHOUSE}
ADMIN_ROLES = {Role.OWNER, Role.ADMIN}


def support_action(order, action: str, reason: str | None = None) -> tuple[str, str, str]:
    """Return new (support_status, order_status, bill_status), enforcing gates."""
    method = PaymentMethod(order.payment_method)
    support = SupportStatus(order.support_status)
    status = OrderStatus(order.status)
    bill = BillStatus(order.bill_status)

    if action == "cancel":
        _require_reason(reason)
        if status in {OrderStatus.DISPATCHED, OrderStatus.CANCELLED}:
            raise ValueError("Order cannot be cancelled in its current state")
        return SupportStatus.CANCELLED, OrderStatus.CANCELLED, bill

    if action in {"not_confirmed", "retry_failed", "address_issue"}:
        _require_reason(reason)
        allowed_states = {OrderStatus.YET_TO_BOOK}
        if action in {"retry_failed", "address_issue"}:
            allowed_states.add(OrderStatus.PENDING_FOLLOW_UP)
        if status not in allowed_states:
            raise ValueError("Follow-up action is only valid before confirmation")
        if action == "address_issue":
            return SupportStatus.ADDRESS_FOLLOW_UP, OrderStatus.PENDING_FOLLOW_UP, bill
        return SupportStatus.NOT_CONFIRMED, OrderStatus.PENDING_FOLLOW_UP, bill

    if action in {"confirm", "retry_confirmed", "address_resolved"}:
        if status not in {OrderStatus.YET_TO_BOOK, OrderStatus.PENDING_FOLLOW_UP}:
            raise ValueError("Order cannot be confirmed in its current state")
        if method == PaymentMethod.COD:
            return SupportStatus.COD_CONFIRMED, OrderStatus.PENDING_BOOKING, bill
        return SupportStatus.PREPAID_CONFIRMED, OrderStatus.PENDING_BILL_ATTACHMENT, BillStatus.PENDING_ATTACHMENT

    if action == "convert_to_prepaid":
        if method != PaymentMethod.COD or status not in {OrderStatus.YET_TO_BOOK, OrderStatus.PENDING_FOLLOW_UP}:
            raise ValueError("Only an unbooked COD order can convert to prepaid")
        order.payment_method = PaymentMethod.PREPAID
        return SupportStatus.PREPAID_CONFIRMED, OrderStatus.PENDING_BILL_ATTACHMENT, BillStatus.PENDING_ATTACHMENT

    raise ValueError("Unsupported support action")


def _require_reason(reason: str | None) -> None:
    if reason is None or not reason.strip():
        raise ValueError("A reason is required for this action")


def warehouse_dispatch(order, dispatched: bool, reason: str | None = None,
                       courier_name: str | None = None, tracking_number: str | None = None) -> tuple[str, str]:
    if OrderStatus(order.status) not in {OrderStatus.READY_FOR_WAREHOUSE_HANDOFF, OrderStatus.NOT_DISPATCHED}:
        raise ValueError("Order is not ready for warehouse dispatch")
    method = PaymentMethod(order.payment_method)
    bill = BillStatus(order.bill_status)
    required_bill = BillStatus.SUBMITTED if method == PaymentMethod.COD else BillStatus.ATTACHED
    if bill != required_bill:
        raise ValueError("Payment-specific bill gate is not satisfied")
    if not dispatched:
        _require_reason(reason)
        return OrderStatus.NOT_DISPATCHED, ShipmentStatus.PICKUP_PENDING
    if method == PaymentMethod.COD:
        if not order.courier_name or not order.tracking_number:
            raise ValueError("COD courier and tracking must come from a confirmed booking")
    else:
        if not courier_name or not tracking_number:
            raise ValueError("Prepaid dispatch requires Warehouse courier and tracking details")
        order.courier_name = courier_name.strip()
        order.tracking_number = tracking_number.strip()
    return OrderStatus.DISPATCHED, ShipmentStatus.PICKUP_PENDING

