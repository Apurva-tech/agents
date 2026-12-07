"""Refund eligibility rules.

This is the only place that decides whether a refund is allowed. The model
never decides eligibility; it can only ask, and the API re-checks these rules
before any refund is written.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from .models import Order, OrderStatus

REFUND_WINDOW = timedelta(days=30)


class Decision(str, Enum):
    ELIGIBLE = "eligible"
    NOT_OWNER = "not_owner"
    NOT_DELIVERED = "not_delivered"
    WINDOW_EXPIRED = "window_expired"
    ALREADY_REFUNDED = "already_refunded"
    INVALID_AMOUNT = "invalid_amount"


@dataclass(frozen=True)
class Eligibility:
    decision: Decision
    message: str
    max_refund_cents: int = 0

    @property
    def eligible(self) -> bool:
        return self.decision is Decision.ELIGIBLE


def check_refund_eligibility(
    order: Order,
    *,
    customer_id: str,
    now: datetime,
    amount_cents: int | None = None,
) -> Eligibility:
    """Decide whether `customer_id` may get a refund on `order`.

    `amount_cents=None` means "the full remaining amount".
    Checks run in a fixed order so the reason given is stable.
    """
    if order.customer_id != customer_id:
        return Eligibility(Decision.NOT_OWNER, "This order does not belong to this customer.")

    if order.status is not OrderStatus.DELIVERED or order.delivered_at is None:
        return Eligibility(
            Decision.NOT_DELIVERED,
            f"Only delivered orders can be refunded; this order is {order.status.value}.",
        )

    if now - order.delivered_at > REFUND_WINDOW:
        return Eligibility(
            Decision.WINDOW_EXPIRED,
            f"The {REFUND_WINDOW.days}-day refund window after delivery has passed.",
        )

    remaining = order.refundable_cents
    if remaining <= 0:
        return Eligibility(Decision.ALREADY_REFUNDED, "This order has already been fully refunded.")

    if amount_cents is not None and not (0 < amount_cents <= remaining):
        return Eligibility(
            Decision.INVALID_AMOUNT,
            f"Refund amount must be between 1 and {remaining} cents.",
            max_refund_cents=remaining,
        )

    return Eligibility(Decision.ELIGIBLE, "Eligible for refund.", max_refund_cents=remaining)
