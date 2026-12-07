"""Human approval and tickets.

Refund flow: request_refund (rules check, creates a pending approval)
-> a person calls approve or reject -> approve writes the refund via
OrderAPI.issue_refund, which checks the rules again.
The agent can only request; approve/reject are for the human operator.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from enum import Enum
from pathlib import Path

from pydantic import BaseModel

from .api import OrderAPI, RefundNotAllowed
from .models import Refund
from .store import DATA_DIR, write_json_atomic

DESK_PATH = DATA_DIR / "desk.runtime.json"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    EXECUTED = "executed"   # approved and refund written
    REJECTED = "rejected"
    FAILED = "failed"       # approved, but rules refused at write time


class Approval(BaseModel):
    approval_id: str
    order_id: str
    customer_id: str
    amount_cents: int
    reason: str
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: datetime
    decided_by: str | None = None
    decided_at: datetime | None = None
    note: str | None = None
    refund_id: str | None = None


class Ticket(BaseModel):
    ticket_id: str
    customer_id: str
    summary: str
    order_id: str | None = None
    created_at: datetime


class DeskError(Exception):
    pass


class SupportDesk:
    def __init__(self, api: OrderAPI, path: Path = DESK_PATH) -> None:
        self.api = api
        self.path = Path(path)

    # --- storage ---
    def _load(self) -> dict:
        if not self.path.exists():
            return {"approvals": [], "tickets": []}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, data: dict) -> None:
        write_json_atomic(self.path, data)

    def _put_approval(self, a: Approval) -> None:
        data = self._load()
        rows = [r for r in data["approvals"] if r["approval_id"] != a.approval_id]
        data["approvals"] = rows + [a.model_dump(mode="json")]
        self._save(data)

    def get_approval(self, approval_id: str) -> Approval:
        for r in self._load()["approvals"]:
            if r["approval_id"] == approval_id:
                return Approval.model_validate(r)
        raise DeskError(f"No approval {approval_id}")

    def list_pending(self) -> list[Approval]:
        return [Approval.model_validate(r) for r in self._load()["approvals"]
                if r["status"] == ApprovalStatus.PENDING.value]

    # --- agent-facing ---
    def request_refund(self, order_id: str, *, customer_id: str, reason: str,
                       amount_cents: int | None = None) -> Approval:
        """Create a pending approval. Raises RefundNotAllowed if ineligible.

        Only one pending approval per order: a repeat request returns it.
        """
        elig = self.api.check_refund(order_id, customer_id=customer_id, amount_cents=amount_cents)
        if not elig.eligible:
            raise RefundNotAllowed(elig)
        for a in self.list_pending():
            if a.order_id == order_id:
                return a
        a = Approval(
            approval_id=f"ap_{uuid.uuid4().hex[:10]}",
            order_id=order_id,
            customer_id=customer_id,
            amount_cents=amount_cents if amount_cents is not None else elig.max_refund_cents,
            reason=reason,
            created_at=self.api.clock(),
        )
        self._put_approval(a)
        return a

    def create_ticket(self, *, customer_id: str, summary: str,
                      order_id: str | None = None) -> Ticket:
        """Hand a case to a person (refused refund the customer disputes, unclear request...)."""
        t = Ticket(ticket_id=f"tk_{uuid.uuid4().hex[:10]}", customer_id=customer_id,
                   summary=summary, order_id=order_id, created_at=self.api.clock())
        data = self._load()
        data["tickets"].append(t.model_dump(mode="json"))
        self._save(data)
        return t

    def list_tickets(self) -> list[Ticket]:
        return [Ticket.model_validate(r) for r in self._load()["tickets"]]

    # --- human-facing ---
    def _decide(self, approval_id: str, approver: str) -> Approval:
        a = self.get_approval(approval_id)
        if a.status is not ApprovalStatus.PENDING:
            raise DeskError(f"Approval {approval_id} is already {a.status.value}")
        if approver == a.customer_id:
            raise DeskError("A customer cannot approve their own refund")
        a.decided_by, a.decided_at = approver, self.api.clock()
        return a

    def approve(self, approval_id: str, *, approver: str) -> Refund:
        a = self._decide(approval_id, approver)
        try:
            refund = self.api.issue_refund(
                a.order_id, customer_id=a.customer_id, reason=a.reason,
                amount_cents=a.amount_cents, idempotency_key=a.approval_id,
                approval_id=a.approval_id,
            )
        except RefundNotAllowed as e:
            a.status, a.note = ApprovalStatus.FAILED, e.eligibility.message
            self._put_approval(a)
            raise
        a.status, a.refund_id = ApprovalStatus.EXECUTED, refund.refund_id
        self._put_approval(a)
        return refund

    def reject(self, approval_id: str, *, approver: str, note: str = "") -> Approval:
        a = self._decide(approval_id, approver)
        a.status, a.note = ApprovalStatus.REJECTED, note or None
        self._put_approval(a)
        return a
