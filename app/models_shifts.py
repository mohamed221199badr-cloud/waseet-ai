"""Cashier shifts (m016). A shift runs from a cashier's dashboard login to their logout
(or until a manager ends it). Orders are attributed to a shift at read time by comparing
orders.created_at with the shift window, so the bot's ordering path never changes.
`order_cashier_overrides` holds the manager's manual correction separately, so the
automatic attribution is never overwritten."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKeyConstraint, Index, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

END_REASONS = ("logout", "relogin", "manager")


class Shift(Base):
    __tablename__ = "shifts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "user_id"], ["users.business_id", "users.id"],
            ondelete="CASCADE", name="fk_shift_user_same_business",
        ),
        Index("ix_shifts_business_started", "business_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    started_at: Mapped[datetime] = mapped_column()          # naive UTC, like orders
    ended_at: Mapped[datetime | None] = mapped_column(nullable=True)
    end_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ended_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class OrderCashierOverride(Base):
    __tablename__ = "order_cashier_overrides"
    __table_args__ = (
        UniqueConstraint("business_id", "order_id", name="uq_cashier_override_order"),
        ForeignKeyConstraint(
            ["business_id", "order_id"], ["orders.business_id", "orders.id"],
            ondelete="CASCADE", name="fk_cashier_override_order_same_business",
        ),
        ForeignKeyConstraint(
            ["business_id", "user_id"], ["users.business_id", "users.id"],
            ondelete="CASCADE", name="fk_cashier_override_user_same_business",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    set_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    set_at: Mapped[datetime] = mapped_column(server_default=func.now())
