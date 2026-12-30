from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.domain.workflow import BillStatus, OrderStatus, PaymentMethod, Role, SupportStatus


class RegisterRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=160)
    organization_slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    organization_id: UUID | None = None


class MemberCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    role: Role
    initial_password: str | None = Field(default=None, min_length=12, max_length=256)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 3600
    organization_id: UUID
    role: Role


class ActorResponse(BaseModel):
    user_id: UUID
    organization_id: UUID
    organization_name: str
    email: EmailStr
    full_name: str
    role: Role
    must_change_password: bool


class MemberResponse(BaseModel):
    user_id: UUID
    full_name: str
    email: EmailStr
    role: Role
    must_change_password: bool


class OrderItemCreate(BaseModel):
    sku: str | None = Field(default=None, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(gt=0, le=10000)
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class OrderCreate(BaseModel):
    source: str = Field(default="MANUAL", min_length=2, max_length=32)
    external_order_id: str = Field(min_length=1, max_length=128)
    customer_name: str = Field(min_length=1, max_length=160)
    customer_email: EmailStr | None = None
    customer_phone: str | None = Field(default=None, max_length=40)
    shipping_address: dict = Field(default_factory=dict)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    total_amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    payment_method: PaymentMethod
    items: list[OrderItemCreate] = Field(default_factory=list, max_length=100)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, value: str) -> str:
        return value.upper()


class OrderItemResponse(OrderItemCreate):
    id: UUID


class BillDocumentSummary(BaseModel):
    id: UUID
    filename: str
    content_type: str
    file_size: int
    sha256: str
    uploaded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrderResponse(BaseModel):
    id: UUID
    source: str
    external_order_id: str
    customer_name: str
    customer_email: EmailStr | None
    customer_phone: str | None
    shipping_address: dict
    currency: str
    total_amount: Decimal
    payment_method: PaymentMethod
    support_status: SupportStatus
    status: OrderStatus
    bill_status: BillStatus
    bill_reference: str | None
    courier_name: str | None
    tracking_number: str | None
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemResponse]
    bill_document: BillDocumentSummary | None = None

    model_config = ConfigDict(from_attributes=True)


class SupportActionRequest(BaseModel):
    action: str = Field(pattern=r"^(confirm|retry_confirmed|not_confirmed|retry_failed|address_issue|address_resolved|cancel|convert_to_prepaid|booking_confirmed|bill_submitted)$")
    reason: str | None = Field(default=None, max_length=1000)
    uniware_reference: str | None = Field(default=None, max_length=128)
    shiprocket_reference: str | None = Field(default=None, max_length=128)
    courier_name: str | None = Field(default=None, max_length=80)
    tracking_number: str | None = Field(default=None, max_length=128)


class DispatchRequest(BaseModel):
    dispatched: bool
    reason: str | None = Field(default=None, max_length=1000)
    courier_name: str | None = Field(default=None, max_length=80)
    tracking_number: str | None = Field(default=None, max_length=128)


class TrackingEventCreate(BaseModel):
    raw_status: str = Field(min_length=1, max_length=160)
    normalized_status: str
    occurred_at: datetime
    location: str | None = Field(default=None, max_length=160)
    reason: str | None = Field(default=None, max_length=1000)
    source: str = Field(default="MANUAL", pattern=r"^(MANUAL|WEBHOOK|POLLING|SYSTEM)$")
    raw_payload: dict = Field(default_factory=dict)

    @field_validator("normalized_status")
    @classmethod
    def supported_status(cls, value: str) -> str:
        allowed = {"PICKUP_PENDING", "PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY", "DELIVERED", "RTO_IN_TRANSIT", "RTO_DELIVERED", "EXCEPTION", "UNKNOWN"}
        value = value.upper()
        if value not in allowed:
            raise ValueError("Unsupported normalized tracking status")
        return value

    @field_validator("occurred_at")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("occurred_at must include a timezone")
        return value.astimezone(timezone.utc)


class ReturnItemCreate(BaseModel):
    order_item_id: UUID
    quantity: int = Field(gt=0, le=10000)
    reason: str = Field(min_length=3, max_length=1000)


class ReturnCreate(BaseModel):
    order_id: UUID
    customer_reason: str = Field(min_length=3, max_length=2000)
    items: list[ReturnItemCreate] = Field(min_length=1, max_length=100)

    @field_validator("items")
    @classmethod
    def unique_order_items(cls, value: list[ReturnItemCreate]) -> list[ReturnItemCreate]:
        ids = [line.order_item_id for line in value]
        if len(ids) != len(set(ids)):
            raise ValueError("Each order item may appear only once in a return request")
        return value


class ReturnDecision(BaseModel):
    approved: bool
    reason: str = Field(min_length=3, max_length=2000)


class ReverseShipmentCreate(BaseModel):
    courier_name: str = Field(min_length=2, max_length=80)
    tracking_number: str = Field(min_length=2, max_length=128)


class InspectionCreate(BaseModel):
    outcome: str = Field(pattern=r"^(REFUND_APPROVED|EXCHANGE_APPROVED|REJECTED)$")
    notes: str = Field(min_length=3, max_length=2000)


class RefundCreate(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def upper_refund_currency(cls, value: str) -> str:
        return value.upper()


class RefundConfirmation(BaseModel):
    transaction_reference: str = Field(min_length=2, max_length=128)


class RefundFailure(BaseModel):
    failure_reason: str = Field(min_length=3, max_length=2000)


class ExchangeCreate(BaseModel):
    replacement_order_id: UUID
    notes: str | None = Field(default=None, max_length=2000)
