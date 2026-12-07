# Order support agent

Practice agent: customers ask about orders and request refunds.

**Flow:** classify intent → `get_order` for status, or refund flow → rules check (only delivered orders) → human confirmation → refund.

**Approval:** the agent can only `request_refund` (creates a pending approval). A person calls `approve` (writes the refund, using the approval ID as idempotency key) or `reject`.

**Key risk:** refunding an ineligible order. Eligibility is decided in code (`rules.py`), never by the model, and `OrderAPI.issue_refund` re-checks the rules at write time.

## Refund rules

A refund is allowed only if all of these hold, checked in this order:

1. The order belongs to the customer asking (`not_owner`).
2. Status is `delivered` (`not_delivered`).
3. Delivered within the last 30 days (`window_expired`).
4. Some amount is still refundable (`already_refunded`).
5. A requested amount is between 1 cent and what remains (`invalid_amount`).

## Layout

```
data/orders.seed.json        seed data (never written to)
data/orders.runtime.json     working copy, created on first run (gitignored)
src/order_support/
  models.py                  Order, Refund (money in integer cents)
  rules.py                   check_refund_eligibility()
  store.py                   JSON store with atomic writes
  api.py                     mock API: get_order, list_orders, check_refund, issue_refund
  desk.py                    approvals (request/approve/reject) and tickets
  agent.py                   intent classifier + bounded tool loop (claude-sonnet-5-5)
  chat.py                    minimal chat for live checks
tests/
```

## Run the tests

```bash
cd order-support-agent
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Live chat

Needs your own API key (`export ANTHROPIC_API_KEY=...`). Uses `claude-sonnet-5-5` with server-side refusal fallback on.

```bash
python -m order_support.chat cust_alice
```

Seed customers: `cust_alice` (ORD-1001 delivered, ORD-1002 shipped), `cust_bob` (ORD-1003 past window, ORD-1004 refunded), `cust_carol` (ORD-1007 partly refunded). The 30-day window uses the real clock, so ORD-1001 stops being refundable after 2026-12-30.

## Phases

- [x] 1. Data, mock API, eligibility rules, tests
- [x] 2. Tickets and human approval
- [x] 3. LLM intent routing and bounded lookup loop
- [ ] 4. CLI and evals
