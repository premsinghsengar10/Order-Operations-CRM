from types import SimpleNamespace

import pytest

from app.domain.workflow import BillStatus, OrderStatus, PaymentMethod, ShipmentStatus, SupportStatus, can_advance_shipment, support_action, warehouse_dispatch


def order(payment: PaymentMethod = PaymentMethod.COD, **overrides):
    values = {
        "payment_method": payment,
        "support_status": SupportStatus.YET_TO_BOOK,
        "status": OrderStatus.YET_TO_BOOK,
        "bill_status": BillStatus.NOT_GENERATED,
        "courier_name": None,
        "tracking_number": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_prepaid_confirmation_requires_attachment_and_never_books():
    item = order(PaymentMethod.PREPAID)
    support, state, bill = support_action(item, "confirm")
    assert support == SupportStatus.PREPAID_CONFIRMED
    assert state == OrderStatus.PENDING_BILL_ATTACHMENT
    assert bill == BillStatus.PENDING_ATTACHMENT
    assert state != OrderStatus.PENDING_BOOKING


def test_cod_confirmation_waits_for_booking():
    support, state, bill = support_action(order(), "confirm")
    assert support == SupportStatus.COD_CONFIRMED
    assert state == OrderStatus.PENDING_BOOKING
    assert bill == BillStatus.NOT_GENERATED


def test_failed_confirmation_requires_reason_and_remains_follow_up():
    with pytest.raises(ValueError, match="reason is required"):
        support_action(order(), "not_confirmed")
    support, state, _ = support_action(order(), "not_confirmed", "Customer asked us to call later")
    assert support == SupportStatus.NOT_CONFIRMED
    assert state == OrderStatus.PENDING_FOLLOW_UP


def test_high_value_conversion_moves_cod_to_prepaid_path():
    item = order()
    support, state, bill = support_action(item, "convert_to_prepaid")
    assert item.payment_method == PaymentMethod.PREPAID
    assert support == SupportStatus.PREPAID_CONFIRMED
    assert state == OrderStatus.PENDING_BILL_ATTACHMENT
    assert bill == BillStatus.PENDING_ATTACHMENT


def test_cod_dispatch_requires_submitted_bill_and_existing_tracking():
    item = order(PaymentMethod.COD, status=OrderStatus.READY_FOR_WAREHOUSE_HANDOFF,
                 bill_status=BillStatus.PENDING_SUBMISSION,
                 courier_name="Carrier X", tracking_number="AWB-1")
    with pytest.raises(ValueError, match="bill gate"):
        warehouse_dispatch(item, True)
    item.bill_status = BillStatus.SUBMITTED
    status, shipment = warehouse_dispatch(item, True)
    assert status == OrderStatus.DISPATCHED
    assert shipment == ShipmentStatus.PICKUP_PENDING


def test_prepaid_dispatch_requires_attachment_and_warehouse_tracking():
    item = order(PaymentMethod.PREPAID, status=OrderStatus.READY_FOR_WAREHOUSE_HANDOFF,
                 bill_status=BillStatus.ATTACHED)
    with pytest.raises(ValueError, match="Warehouse courier"):
        warehouse_dispatch(item, True)
    status, shipment = warehouse_dispatch(item, True, courier_name="Carrier Y", tracking_number="AWB-2")
    assert status == OrderStatus.DISPATCHED
    assert shipment == ShipmentStatus.PICKUP_PENDING
    assert item.tracking_number == "AWB-2"


def test_not_dispatched_requires_reason():
    item = order(PaymentMethod.PREPAID, status=OrderStatus.READY_FOR_WAREHOUSE_HANDOFF,
                 bill_status=BillStatus.ATTACHED)
    with pytest.raises(ValueError, match="reason is required"):
        warehouse_dispatch(item, False)
    status, shipment = warehouse_dispatch(item, False, "Packing issue")
    assert status == OrderStatus.NOT_DISPATCHED
    assert shipment == ShipmentStatus.PICKUP_PENDING


def test_pickup_pending_requires_explicit_carrier_events_and_can_accept_late_scan_gaps():
    assert can_advance_shipment(ShipmentStatus.PICKUP_PENDING, ShipmentStatus.PICKED_UP)
    assert can_advance_shipment(ShipmentStatus.PICKUP_PENDING, ShipmentStatus.IN_TRANSIT)
    assert can_advance_shipment(ShipmentStatus.PICKUP_PENDING, ShipmentStatus.DELIVERED)
    assert not can_advance_shipment(ShipmentStatus.PICKUP_PENDING, ShipmentStatus.RTO_DELIVERED)


def test_terminal_delivery_does_not_regress_to_return_in_transit():
    assert not can_advance_shipment(ShipmentStatus.DELIVERED, ShipmentStatus.IN_TRANSIT)
    assert not can_advance_shipment(ShipmentStatus.RTO_DELIVERED, ShipmentStatus.RTO_IN_TRANSIT)


def test_rto_delivery_requires_the_rto_path():
    assert can_advance_shipment(ShipmentStatus.RTO_IN_TRANSIT, ShipmentStatus.RTO_DELIVERED)
    assert not can_advance_shipment(ShipmentStatus.IN_TRANSIT, ShipmentStatus.RTO_DELIVERED)
