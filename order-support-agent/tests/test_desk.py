from datetime import timedelta

import pytest

from order_support.api import OrderAPI, RefundNotAllowed
from order_support.desk import ApprovalStatus, DeskError, SupportDesk
from order_support.rules import Decision

from conftest import NOW


@pytest.fixture
def desk(api, tmp_path):
    return SupportDesk(api, path=tmp_path / "desk.json")


def test_shipped_order_gets_no_approval(desk):
    with pytest.raises(RefundNotAllowed) as exc:
        desk.request_refund("ORD-1002", customer_id="cust_alice", reason="x")
    assert exc.value.eligibility.decision is Decision.NOT_DELIVERED
    assert desk.list_pending() == []


def test_no_refund_until_approved(desk, store):
    a = desk.request_refund("ORD-1001", customer_id="cust_alice", reason="damaged")
    assert a.status is ApprovalStatus.PENDING and a.amount_cents == 2998
    assert store.get("ORD-1001").refunds == []

    refund = desk.approve(a.approval_id, approver="ops_dana")
    assert store.get("ORD-1001").refunds[0].refund_id == refund.refund_id
    a = desk.get_approval(a.approval_id)
    assert a.status is ApprovalStatus.EXECUTED and a.decided_by == "ops_dana"


def test_reject_writes_nothing(desk, store):
    a = desk.request_refund("ORD-1001", customer_id="cust_alice", reason="x")
    desk.reject(a.approval_id, approver="ops_dana", note="photo shows no damage")
    assert store.get("ORD-1001").refunds == []
    assert desk.get_approval(a.approval_id).status is ApprovalStatus.REJECTED


def test_decision_only_once(desk):
    a = desk.request_refund("ORD-1001", customer_id="cust_alice", reason="x")
    desk.approve(a.approval_id, approver="ops_dana")
    with pytest.raises(DeskError):
        desk.approve(a.approval_id, approver="ops_dana")
    with pytest.raises(DeskError):
        desk.reject(a.approval_id, approver="ops_dana")


def test_customer_cannot_self_approve(desk):
    a = desk.request_refund("ORD-1001", customer_id="cust_alice", reason="x")
    with pytest.raises(DeskError):
        desk.approve(a.approval_id, approver="cust_alice")


def test_repeat_request_reuses_pending(desk):
    a1 = desk.request_refund("ORD-1001", customer_id="cust_alice", reason="x")
    a2 = desk.request_refund("ORD-1001", customer_id="cust_alice", reason="x again")
    assert a1.approval_id == a2.approval_id and len(desk.list_pending()) == 1


def test_approval_fails_if_window_closed_before_approve(store, tmp_path):
    clock = {"now": NOW}
    desk = SupportDesk(OrderAPI(store, clock=lambda: clock["now"]), path=tmp_path / "d.json")
    a = desk.request_refund("ORD-1001", customer_id="cust_alice", reason="x")
    clock["now"] = NOW + timedelta(days=60)
    with pytest.raises(RefundNotAllowed):
        desk.approve(a.approval_id, approver="ops_dana")
    assert store.get("ORD-1001").refunds == []
    assert desk.get_approval(a.approval_id).status is ApprovalStatus.FAILED


def test_create_ticket(desk):
    t = desk.create_ticket(customer_id="cust_bob", order_id="ORD-1003", summary="Wants refund after window")
    assert [x.ticket_id for x in desk.list_tickets()] == [t.ticket_id]
