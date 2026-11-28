"""m016: cashier shifts and manager overrides of the attributed cashier.

Purely additive: two new tables, no change to any existing table. The live bot never
reads or writes them, so old and new code run against either schema. Downgrade drops
only these two tables.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "m016_shifts"
down_revision = "m015_item_emoji_photo_url"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shifts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("end_reason", sa.String(20), nullable=True),
        sa.Column("ended_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["business_id", "user_id"], ["users.business_id", "users.id"],
                                ondelete="CASCADE", name="fk_shift_user_same_business"),
    )
    op.create_index("ix_shifts_business_id", "shifts", ["business_id"])
    op.create_index("ix_shifts_user_id", "shifts", ["user_id"])
    op.create_index("ix_shifts_business_started", "shifts", ["business_id", "started_at"])
    op.create_table(
        "order_cashier_overrides",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("business_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("set_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("set_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "order_id", name="uq_cashier_override_order"),
        sa.ForeignKeyConstraint(["business_id", "order_id"], ["orders.business_id", "orders.id"],
                                ondelete="CASCADE",
                                name="fk_cashier_override_order_same_business"),
        sa.ForeignKeyConstraint(["business_id", "user_id"], ["users.business_id", "users.id"],
                                ondelete="CASCADE",
                                name="fk_cashier_override_user_same_business"),
    )
    op.create_index("ix_order_cashier_overrides_business_id", "order_cashier_overrides",
                    ["business_id"])


def downgrade() -> None:
    op.drop_table("order_cashier_overrides")
    op.drop_table("shifts")
