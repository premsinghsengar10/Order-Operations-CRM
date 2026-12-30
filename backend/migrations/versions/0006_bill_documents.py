"""Store tenant-scoped PDF bill documents for orders."""
from alembic import op
import sqlalchemy as sa

revision = "0006_bill_documents"
down_revision = "0005_membership_password_reset"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bill_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=80), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "order_id"], ["orders.organization_id", "orders.id"],
                                name="fk_bill_documents_org_order", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "order_id", name="uq_bill_documents_org_order"),
    )
    op.create_index("ix_bill_documents_organization_id", "bill_documents", ["organization_id"])
    op.create_index("ix_bill_documents_order_id", "bill_documents", ["order_id"])


def downgrade() -> None:
    op.drop_index("ix_bill_documents_order_id", table_name="bill_documents")
    op.drop_index("ix_bill_documents_organization_id", table_name="bill_documents")
    op.drop_table("bill_documents")
