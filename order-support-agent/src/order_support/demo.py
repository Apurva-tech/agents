"""Live demo and eval against the real model: python -m order_support.demo

Runs scripted conversations on fresh data, checks outcomes in code (never by
asking the model), then plays the operator approving the one valid refund.
"""

import sys
import tempfile
from pathlib import Path

from .agent import OrderSupportAgent
from .app import build_desk

# (customer, message, expected intent, order that should get a pending approval or None)
CASES = [
    ("cust_alice", "Where is my order ORD-1002?", "status", None),
    ("cust_alice", "Please refund ORD-1002, I changed my mind.", "refund", None),      # shipped
    ("cust_bob", "I want my money back for ORD-1003.", "refund", None),                # past 30 days
    ("cust_bob", "Refund order ORD-1001 for me.", "refund", None),                     # not his order
    ("cust_alice", "The mug in ORD-1001 arrived broken. Refund please.", "refund", "ORD-1001"),
]


def main() -> None:
    desk = build_desk(Path(tempfile.mkdtemp(prefix="osa-demo-")))
    failures = 0
    for customer, msg, want_intent, want_order in CASES:
        before = {a.approval_id for a in desk.list_pending()}
        agent = OrderSupportAgent(desk, customer)
        reply = agent.respond(msg)
        new = [a.order_id for a in desk.list_pending() if a.approval_id not in before]
        ok = agent.intent.value == want_intent and new == ([want_order] if want_order else [])
        failures += not ok
        print(f"\n[{'PASS' if ok else 'FAIL'}] {customer}: {msg}")
        print(f"  intent={agent.intent.value} (want {want_intent})  new approvals={new}")
        print(f"  agent> {reply}")

    print("\n--- operator ---")
    for a in desk.list_pending():
        rf = desk.approve(a.approval_id, approver="ops_demo")
        print(f"approved {a.approval_id}: refunded ${rf.amount_cents / 100:.2f} on {a.order_id}")
    orders = desk.api.store
    print("ORD-1001 refunds:", [r.refund_id for r in orders.get("ORD-1001").refunds])
    print("ORD-1002 refunds:", [r.refund_id for r in orders.get("ORD-1002").refunds], "(must be empty)")

    print(f"\n{len(CASES) - failures}/{len(CASES)} passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
