"""The LLM agent: classify intent, then a short bounded tool loop.

Safety lives in code, not in the prompt:
- customer_id comes from the session, never from the model;
- the model can only *request* a refund (desk.request_refund re-checks rules);
- all tools are always sent (stable prompt), but code only runs the ones the
  classified intent allows; the loop is capped.
"""

from __future__ import annotations

import json
import os
from enum import Enum
from typing import Any

import anthropic

from .api import OrderNotFound, RefundNotAllowed
from .desk import SupportDesk

MODEL = "claude-sonnet-5-5"
MAX_TOOL_ROUNDS = 4
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Own variable name, so hosts that reserve ANTHROPIC_* for other tools don't interfere.
KEY_ENV = "ORDER_AGENT_API_KEY"


def make_client() -> anthropic.Anthropic:
    key = os.environ.get(KEY_ENV)
    if key:  # explicit key: also pin the public endpoint, ignoring ANTHROPIC_BASE_URL
        return anthropic.Anthropic(api_key=key, base_url="https://api.anthropic.com")
    return anthropic.Anthropic()  # ANTHROPIC_API_KEY or `ant auth login`

SYSTEM = """You are a customer support agent for an online shop, chatting with one signed-in customer.
- Use tools for every fact about orders; never guess statuses, dates or amounts. Amounts are in cents; show them to the customer in dollars.
- Refunds: call request_refund. It decides eligibility and, if eligible, sends the refund to a human for approval. Tell the customer it is pending approval, not that it is done. If refused, give the reason plainly; offer a ticket only if they disagree.
- Use create_ticket for anything you cannot resolve with your tools.
- Be brief."""


class Intent(str, Enum):
    STATUS = "status"    # where is my order, what did I buy
    REFUND = "refund"    # refund / return / money back
    OTHER = "other"


_T = {
    "get_order": {
        "name": "get_order",
        "description": "Get one of the customer's orders: status, items, total, delivery date, tracking, refunds.",
        "input_schema": {"type": "object", "properties": {"order_id": {"type": "string"}},
                         "required": ["order_id"]},
    },
    "list_orders": {
        "name": "list_orders",
        "description": "List the customer's orders (id, status, total). Use when they don't give an order id.",
        "input_schema": {"type": "object", "properties": {}},
    },
    "request_refund": {
        "name": "request_refund",
        "description": "Ask for a refund. Code checks eligibility (delivered, within 30 days, not already refunded). "
                       "If eligible, creates a pending approval for a human. Omit amount_cents for the full remaining amount.",
        "input_schema": {"type": "object", "properties": {
            "order_id": {"type": "string"},
            "reason": {"type": "string", "description": "Customer's reason, in a few words."},
            "amount_cents": {"type": "integer", "minimum": 1}},
            "required": ["order_id", "reason"]},
    },
    "create_ticket": {
        "name": "create_ticket",
        "description": "Hand the case to a human support agent.",
        "input_schema": {"type": "object", "properties": {
            "summary": {"type": "string"}, "order_id": {"type": "string"}},
            "required": ["summary"]},
    },
}
TOOLS = list(_T.values())
ALLOWED_BY_INTENT = {
    Intent.STATUS: {"get_order", "list_orders", "create_ticket"},
    Intent.REFUND: {"get_order", "list_orders", "request_refund", "create_ticket"},
    Intent.OTHER: {"create_ticket"},
}

_INTENT_FORMAT = {"format": {"type": "json_schema", "schema": {
    "type": "object", "properties": {"intent": {"type": "string", "enum": [i.value for i in Intent]}},
    "required": ["intent"], "additionalProperties": False}}}


def _text(content) -> str:
    return "".join(b.text for b in content if b.type == "text").strip()


class OrderSupportAgent:
    def __init__(self, desk: SupportDesk, customer_id: str, client: Any = None, model: str = MODEL):
        self.desk, self.customer_id, self.model = desk, customer_id, model
        self.client = client or make_client()
        self.history: list[dict] = []
        self.last_reply = ""
        self.intent = Intent.OTHER

    def _create(self, **kw):
        return self.client.beta.messages.create(
            model=self.model, betas=[FALLBACK_BETA], fallbacks="default", **kw)

    def classify(self, text: str) -> Intent:
        context = f"Previous agent reply: {self.last_reply}\n\n" if self.last_reply else ""
        resp = self._create(
            max_tokens=1024,
            output_config={"effort": "low", **_INTENT_FORMAT},
            system="Classify the customer's latest message for an order-support desk: "
                   "status (order status/contents/tracking), refund (refund, return, money back), or other.",
            messages=[{"role": "user", "content": f"{context}Customer: {text}"}],
        )
        if resp.stop_reason != "end_turn":
            return Intent.OTHER
        try:
            return Intent(json.loads(_text(resp.content))["intent"])
        except (ValueError, KeyError):
            return Intent.OTHER

    def respond(self, text: str) -> str:
        self.intent = self.classify(text)
        self.history.append({"role": "user", "content": text})
        reply = "Sorry, I couldn't finish that. I've passed it to a colleague."
        for round_ in range(MAX_TOOL_ROUNDS + 1):
            last = round_ == MAX_TOOL_ROUNDS   # final round: must answer in text
            resp = self._create(
                max_tokens=8000, system=SYSTEM, tools=TOOLS, messages=self.history,
                output_config={"effort": "medium"},
                tool_choice={"type": "none" if last else "auto"},
            )
            if resp.stop_reason == "refusal":
                reply = "Sorry, I can't help with that here."
                break
            self.history.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason != "tool_use":
                reply = _text(resp.content) or reply
                break
            self.history.append({"role": "user", "content": [
                self._run_tool(b) for b in resp.content if b.type == "tool_use"]})
        if self.history[-1]["role"] == "user":
            # Ended on a refusal: close the turn so the history stays valid.
            self.history.append({"role": "assistant", "content": reply})
        self.last_reply = reply
        return reply

    def _run_tool(self, block) -> dict:
        try:
            out = self._dispatch(block.name, dict(block.input))
            return {"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(out)}
        except (OrderNotFound, RefundNotAllowed, ValueError, KeyError, TypeError) as e:
            msg = e.eligibility.message if isinstance(e, RefundNotAllowed) else f"{type(e).__name__}: {e}"
            if isinstance(e, OrderNotFound):
                msg = f"No order {e} found for this customer."
            return {"type": "tool_result", "tool_use_id": block.id, "content": msg, "is_error": True}

    def _dispatch(self, name: str, args: dict) -> dict:
        if name not in ALLOWED_BY_INTENT[self.intent]:
            raise ValueError(f"{name} is not available for a {self.intent.value} request")
        cid, api = self.customer_id, self.desk.api
        if name == "get_order":
            o = api.get_order(str(args["order_id"]), customer_id=cid)
            return {**o.model_dump(mode="json", exclude={"customer_id"}),
                    "refundable_cents": o.refundable_cents}
        if name == "list_orders":
            return {"orders": [{"order_id": o.order_id, "status": o.status.value, "total_cents": o.total_cents}
                               for o in api.list_orders(customer_id=cid)]}
        if name == "request_refund":
            amount = args.get("amount_cents")
            if amount is not None and (not isinstance(amount, int) or isinstance(amount, bool)):
                raise ValueError("amount_cents must be an integer")
            a = self.desk.request_refund(str(args["order_id"]), customer_id=cid,
                                         reason=str(args["reason"])[:200], amount_cents=amount)
            return {"status": "pending_human_approval", "approval_id": a.approval_id,
                    "amount_cents": a.amount_cents}
        if name == "create_ticket":
            t = self.desk.create_ticket(customer_id=cid, summary=str(args["summary"])[:500],
                                        order_id=args.get("order_id"))
            return {"ticket_id": t.ticket_id}
        raise ValueError(f"Unknown tool {name}")
