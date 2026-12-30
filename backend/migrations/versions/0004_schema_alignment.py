"""Align standalone tenant FK and redundant email index with ORM metadata."""
from alembic import op

revision = "0004_schema_alignment"
down_revision = "0003_returns_finance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_foreign_key("fk_shipments_organization_id", "shipments", "organizations",
                          ["organization_id"], ["id"], ondelete="CASCADE")
    op.drop_index("ix_users_email", table_name="users")


def downgrade() -> None:
    op.create_index("ix_users_email", "users", ["email"], unique=False)
    op.drop_constraint("fk_shipments_organization_id", "shipments", type_="foreignkey")

