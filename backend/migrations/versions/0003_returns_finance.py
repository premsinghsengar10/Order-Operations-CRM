"""Manual return, reverse logistics, inspection, refund, and exchange records."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_returns_finance"
down_revision = "0002_tracking_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "return_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("customer_reason", sa.Text(), nullable=False),
        sa.Column("decision_reason", sa.Text()),
        sa.Column("inspection_outcome", sa.String(24)),
        sa.Column("status", sa.String(32), nullable=False, server_default="REQUESTED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_returns_org_id"),
        sa.ForeignKeyConstraint(["organization_id", "order_id"], ["orders.organization_id", "orders.id"], ondelete="CASCADE", name="fk_returns_org_order"),
    )
    op.create_index("ix_return_requests_organization_id", "return_requests", ["organization_id"])
    op.create_index("ix_return_requests_order_id", "return_requests", ["order_id"])
    op.create_index("ix_returns_org_status_created", "return_requests", ["organization_id", "status", "created_at"])
    op.create_table(
        "return_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("return_request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("return_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_item_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("order_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("sku", sa.String(80)),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
    )
    op.create_index("ix_return_items_return_request_id", "return_items", ["return_request_id"])
    op.create_index("ix_return_items_order_item_id", "return_items", ["order_item_id"])
    op.create_table(
        "reverse_shipments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("return_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("courier_name", sa.String(80), nullable=False),
        sa.Column("tracking_number", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="IN_TRANSIT"),
        sa.Column("received_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "tracking_number", name="uq_reverse_shipments_org_tracking"),
        sa.ForeignKeyConstraint(["organization_id", "return_request_id"], ["return_requests.organization_id", "return_requests.id"], ondelete="CASCADE", name="fk_reverse_shipments_org_return"),
    )
    op.create_index("ix_reverse_shipments_organization_id", "reverse_shipments", ["organization_id"])
    op.create_index("ix_reverse_shipments_return_request_id", "reverse_shipments", ["return_request_id"])
    op.create_table(
        "return_inspections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("return_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("inspector_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("outcome", sa.String(24), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("inspected_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id", "return_request_id"], ["return_requests.organization_id", "return_requests.id"], ondelete="CASCADE", name="fk_inspections_org_return"),
    )
    op.create_index("ix_return_inspections_organization_id", "return_inspections", ["organization_id"])
    op.create_index("ix_return_inspections_return_request_id", "return_inspections", ["return_request_id"])
    op.create_table(
        "refund_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("return_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("transaction_reference", sa.String(128)),
        sa.Column("failure_reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["organization_id", "return_request_id"], ["return_requests.organization_id", "return_requests.id"], ondelete="CASCADE", name="fk_refunds_org_return"),
    )
    op.create_index("ix_refund_records_organization_id", "refund_records", ["organization_id"])
    op.create_index("ix_refund_records_return_request_id", "refund_records", ["return_request_id"])
    op.create_table(
        "exchange_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("return_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("replacement_order_id", postgresql.UUID(as_uuid=True)),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING_FULFILLMENT"),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id", "return_request_id"], ["return_requests.organization_id", "return_requests.id"], ondelete="CASCADE", name="fk_exchanges_org_return"),
        sa.ForeignKeyConstraint(["organization_id", "replacement_order_id"], ["orders.organization_id", "orders.id"], ondelete="RESTRICT", name="fk_exchanges_org_replacement_order"),
    )
    op.create_index("ix_exchange_records_organization_id", "exchange_records", ["organization_id"])
    op.create_index("ix_exchange_records_return_request_id", "exchange_records", ["return_request_id"])


def downgrade() -> None:
    op.drop_table("exchange_records")
    op.drop_table("refund_records")
    op.drop_table("return_inspections")
    op.drop_table("reverse_shipments")
    op.drop_table("return_items")
    op.drop_table("return_requests")

