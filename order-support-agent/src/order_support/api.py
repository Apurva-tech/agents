"""Mock order API over the JSON store.

These are the only operations the agent can reach. `issue_refund` re-runs the
eligibility rules itself, so an ineligible refund fails even if a caller skips
the check.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from .models import Order, Refund
from .rules import Eligibility, check_refund_eligibility
from .store import OrderStore


class OrderNotFound(Exception):
    pass


class RefundNotAllowed(Exception):
    def __init__(self, eligibility: Eligibility) -> None:
        super().__init__(eligibility.message)
        self.eligibility = eligibility


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OrderAPI:
    def __init__(self, store: OrderStore, clock: Callable[[], datetime] = _utcnow) -> None:
        self.store = store
        self.clock = clock

    def get_order(self, order_id: str, *, customer_id: str) -> Order:
        """Return the order if it exists and belongs to `customer_id`.

        A missing order and someone else's order give the same error, so the
        API does not reveal which order IDs exist.
        """
        order = self.store.get(order_id)
        if order is None or order.customer_id != customer_id:
            raise OrderNotFound(order_id)
        return order

    def list_orders(self, *, customer_id: str) -> list[Order]:
        return [o for o in self.store.all() if o.customer_id == customer_id]

    def check_refund(
        self, order_id: str, *, customer_id: str, amount_cents: int | None = None
    ) -> Eligibility:
        order = self.get_order(order_id, customer_id=customer_id)
        return check_refund_eligibility(
            order, customer_id=customer_id, now=self.clock(), amount_cents=amount_cents
        )

    def issue_refund(
        self,
        order_id: str,
        *,
        customer_id: str,
        reason: str,
        idempotency_key: str,
        amount_cents: int | None = None,
        approval_id: str | None = None,
    ) -> Refund:
        """Write a refund. Raises RefundNotAllowed if the rules say no.

        Calling again with the same `idempotency_key` returns the first refund
        instead of paying twice.
        """
        order = self.get_order(order_id, customer_id=customer_id)

        for existing in order.refunds:
            if existing.idempotency_key == idempotency_key:
                return existing

        now = self.clock()
        elig = check_refund_eligibility(
            order, customer_id=customer_id, now=now, amount_cents=amount_cents
        )
        if not elig.eligible:
            raise RefundNotAllowed(elig)

        refund = Refund(
            refund_id=f"rf_{uuid.uuid4().hex[:12]}",
            amount_cents=amount_cents if amount_cents is not None else elig.max_refund_cents,
            reason=reason,
            created_at=now,
            idempotency_key=idempotency_key,
            approval_id=approval_id,
        )
        order.refunds.append(refund)
        self.store.save(order)
        return refund
