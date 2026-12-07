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
  app.py                     wiring for the commands below
  chat.py / operator.py      customer chat / human approval CLI
  demo.py                    live demo + eval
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

Needs your own API key: `ORDER_AGENT_API_KEY` (preferred; also pins `https://api.anthropic.com`) or `ANTHROPIC_API_KEY` / `ant auth login`. In Claude Code cloud sessions use `ORDER_AGENT_API_KEY`: there `ANTHROPIC_API_KEY` is not passed through and `ANTHROPIC_BASE_URL` points elsewhere. Uses `claude-sonnet-5-5` with server-side refusal fallback on.

```bash
python -m order_support.chat cust_alice
```

Approve or reject what the agent requested (as a human operator):

```bash
python -m order_support.operator list
python -m order_support.operator --as dana approve ap_xxxx
python -m order_support.operator reject ap_xxxx "photo shows no damage"
python -m order_support.operator tickets
```

Delete `data/*.runtime.json` to start over.

## Live demo / eval

Runs 5 scripted conversations on fresh data against the real model, checks outcomes in code, then approves the valid refund:

```bash
python -m order_support.demo
```

Seed customers: `cust_alice` (ORD-1001 delivered, ORD-1002 shipped), `cust_bob` (ORD-1003 past window, ORD-1004 refunded), `cust_carol` (ORD-1007 partly refunded). Seed dates are shifted to today on first run, so the cases stay valid.

## Phases

- [x] 1. Data, mock API, eligibility rules, tests
- [x] 2. Tickets and human approval
- [x] 3. LLM intent routing and bounded lookup loop
- [x] 4. CLI and evals
