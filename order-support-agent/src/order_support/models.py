"""Data models for orders and refunds.

Money is stored as integer cents to avoid float rounding.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class OrderStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class LineItem(BaseModel):
    sku: str
    name: str
    quantity: int = Field(ge=1)
    unit_price_cents: int = Field(ge=0)


class Refund(BaseModel):
    refund_id: str
    amount_cents: int = Field(gt=0)
    reason: str
    created_at: datetime
    idempotency_key: str
    approval_id: str | None = None


class Order(BaseModel):
    order_id: str
    customer_id: str
    status: OrderStatus
    items: list[LineItem]
    total_cents: int = Field(ge=0)
    created_at: datetime
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    tracking_number: str | None = None
    refunds: list[Refund] = Field(default_factory=list)

    @property
    def refunded_cents(self) -> int:
        return sum(r.amount_cents for r in self.refunds)

    @property
    def refundable_cents(self) -> int:
        return max(self.total_cents - self.refunded_cents, 0)
