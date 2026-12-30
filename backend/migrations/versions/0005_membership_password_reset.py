"""Require newly provisioned team accounts to change their initial password."""
from alembic import op
import sqlalchemy as sa

revision = "0005_membership_password_reset"
down_revision = "0004_schema_alignment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("users", "must_change_password")
