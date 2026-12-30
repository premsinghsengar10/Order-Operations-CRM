"""Persist deduplicated carrier tracking events."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_tracking_events"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("uq_shipments_org_id", "shipments", ["organization_id", "id"])
    op.create_table(
        "tracking_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("shipment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("raw_status", sa.String(160), nullable=False),
        sa.Column("normalized_status", sa.String(32), nullable=False),
        sa.Column("location", sa.String(160)),
        sa.Column("reason", sa.Text()),
        sa.Column("source", sa.String(24), nullable=False, server_default="MANUAL"),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("shipment_id", "fingerprint", name="uq_tracking_event_fingerprint"),
        sa.ForeignKeyConstraint(["organization_id", "shipment_id"], ["shipments.organization_id", "shipments.id"], ondelete="CASCADE", name="fk_tracking_events_org_shipment"),
    )
    op.create_index("ix_tracking_events_shipment_id", "tracking_events", ["shipment_id"])
    op.create_index("ix_tracking_events_org_occurred", "tracking_events", ["organization_id", "occurred_at"])


def downgrade() -> None:
    op.drop_table("tracking_events")
    op.drop_constraint("uq_shipments_org_id", "shipments", type_="unique")

