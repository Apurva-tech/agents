from datetime import timedelta

import pytest

from order_support.api import OrderAPI, OrderNotFound, RefundNotAllowed
from order_support.rules import Decision, check_refund_eligibility

from conftest import NOW


# --- First test from the spec: a refund on a shipped order must be refused. ---

def test_refund_on_shipped_order_is_refused(api, store):
    with pytest.raises(RefundNotAllowed) as exc:
        api.issue_refund("ORD-1002", customer_id="cust_alice", reason="changed mind",
                         idempotency_key="k1")
    assert exc.value.eligibility.decision is Decision.NOT_DELIVERED
    # Nothing was written.
    assert store.get("ORD-1002").refunds == []


# --- Eligibility rules ---

@pytest.mark.parametrize(
    "order_id, customer_id, expected",
    [
        ("ORD-1001", "cust_alice", Decision.ELIGIBLE),
        ("ORD-1002", "cust_alice", Decision.NOT_DELIVERED),      # shipped
        ("ORD-1003", "cust_bob", Decision.WINDOW_EXPIRED),       # delivered 67 days ago
        ("ORD-1004", "cust_bob", Decision.ALREADY_REFUNDED),     # fully refunded
        ("ORD-1007", "cust_carol", Decision.ELIGIBLE),           # partly refunded
        ("ORD-1001", "cust_bob", Decision.NOT_OWNER),            # someone else's order
    ],
)
def test_eligibility_decisions(store, order_id, customer_id, expected):
    order = store.get(order_id)
    assert check_refund_eligibility(order, customer_id=customer_id, now=NOW).decision is expected


def test_window_boundary(store):
    order = store.get("ORD-1001")
    at_30_days = order.delivered_at + timedelta(days=30)
    just_after = at_30_days + timedelta(seconds=1)
    assert check_refund_eligibility(order, customer_id="cust_alice", now=at_30_days).eligible
    assert (check_refund_eligibility(order, customer_id="cust_alice", now=just_after).decision
            is Decision.WINDOW_EXPIRED)


def test_partial_refund_limited_to_remaining(store):
    order = store.get("ORD-1007")  # 4000 total, 1500 already refunded
    ok = check_refund_eligibility(order, customer_id="cust_carol", now=NOW, amount_cents=2500)
    assert ok.eligible and ok.max_refund_cents == 2500
    too_much = check_refund_eligibility(order, customer_id="cust_carol", now=NOW, amount_cents=2501)
    assert too_much.decision is Decision.INVALID_AMOUNT


@pytest.mark.parametrize("amount", [0, -100])
def test_non_positive_amount_rejected(store, amount):
    order = store.get("ORD-1001")
    r = check_refund_eligibility(order, customer_id="cust_alice", now=NOW, amount_cents=amount)
    assert r.decision is Decision.INVALID_AMOUNT


# --- API behaviour ---

def test_full_refund_written_and_persisted(api, store):
    refund = api.issue_refund("ORD-1001", customer_id="cust_alice", reason="damaged",
                              idempotency_key="k-full")
    assert refund.amount_cents == 2998
    assert store.get("ORD-1001").refundable_cents == 0
    # A second refund on the same order is now refused.
    with pytest.raises(RefundNotAllowed) as exc:
        api.issue_refund("ORD-1001", customer_id="cust_alice", reason="again",
                         idempotency_key="k-other")
    assert exc.value.eligibility.decision is Decision.ALREADY_REFUNDED


def test_same_idempotency_key_does_not_pay_twice(api, store):
    first = api.issue_refund("ORD-1001", customer_id="cust_alice", reason="damaged",
                             idempotency_key="k-same", amount_cents=1000)
    second = api.issue_refund("ORD-1001", customer_id="cust_alice", reason="damaged",
                              idempotency_key="k-same", amount_cents=1000)
    assert first.refund_id == second.refund_id
    assert len(store.get("ORD-1001").refunds) == 1


def test_window_checked_at_write_time(store):
    # Eligible when checked, but the clock moves past the window before the write.
    clock = {"now": NOW}
    api = OrderAPI(store, clock=lambda: clock["now"])
    assert api.check_refund("ORD-1001", customer_id="cust_alice").eligible
    clock["now"] = NOW + timedelta(days=60)
    with pytest.raises(RefundNotAllowed):
        api.issue_refund("ORD-1001", customer_id="cust_alice", reason="late",
                         idempotency_key="k-late")


def test_other_customers_order_looks_missing(api):
    with pytest.raises(OrderNotFound):
        api.get_order("ORD-1001", customer_id="cust_bob")
    with pytest.raises(OrderNotFound):
        api.get_order("ORD-9999", customer_id="cust_alice")
    with pytest.raises(OrderNotFound):
        api.issue_refund("ORD-1001", customer_id="cust_bob", reason="x", idempotency_key="k")


def test_list_orders_scoped_to_customer(api):
    ids = {o.order_id for o in api.list_orders(customer_id="cust_alice")}
    assert ids == {"ORD-1001", "ORD-1002"}


def test_seed_file_never_modified(api):
    from order_support.store import SEED_PATH
    before = SEED_PATH.read_bytes()
    api.issue_refund("ORD-1001", customer_id="cust_alice", reason="x", idempotency_key="k")
    assert SEED_PATH.read_bytes() == before


def test_rebase_keeps_seed_cases_valid(tmp_path):
    from order_support.store import OrderStore
    later = NOW + timedelta(days=400)
    api = OrderAPI(OrderStore(tmp_path / "o.json", rebase_to=later), clock=lambda: later)
    assert api.check_refund("ORD-1001", customer_id="cust_alice").eligible
    assert api.check_refund("ORD-1003", customer_id="cust_bob").decision is Decision.WINDOW_EXPIRED
