"""Agent tests with a scripted fake client: no API calls, no tokens."""

import json
from types import SimpleNamespace as NS

import pytest

from order_support.agent import MAX_TOOL_ROUNDS, OrderSupportAgent
from order_support.desk import SupportDesk


def text(t, stop="end_turn"):
    return NS(stop_reason=stop, content=[NS(type="text", text=t)])


def tool(name, i=0, **inp):
    return NS(stop_reason="tool_use", content=[NS(type="tool_use", id=f"tu_{name}_{i}", name=name, input=inp)])


class FakeClient:
    """Classify calls (they send output_config.format) pop `intents`; others pop `turns`."""

    def __init__(self, intents, turns):
        self.intents, self.turns, self.calls = list(intents), list(turns), []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        if "format" in kw.get("output_config", {}):
            return text(json.dumps({"intent": self.intents.pop(0)}))
        return self.turns.pop(0)


@pytest.fixture
def desk(api, tmp_path):
    return SupportDesk(api, path=tmp_path / "desk.json")


def agent(desk, intents, turns, customer="cust_alice"):
    fake = FakeClient(intents, turns)
    return OrderSupportAgent(desk, customer, client=fake), fake


def tool_results(a):
    """All tool_result blocks in the agent's history."""
    return [b for m in a.history if m["role"] == "user" and isinstance(m["content"], list)
            for b in m["content"]]


def test_refund_on_shipped_order_refused(desk):
    a, fake = agent(desk, ["refund"], [
        tool("request_refund", order_id="ORD-1002", reason="changed mind"),
        text("Sorry, that order hasn't been delivered yet."),
    ])
    a.respond("Refund ORD-1002 please")
    res = tool_results(a)[0]
    assert res["is_error"] and "Only delivered orders" in res["content"]
    assert desk.list_pending() == [] and desk.api.store.get("ORD-1002").refunds == []


def test_eligible_refund_only_creates_pending_approval(desk):
    a, fake = agent(desk, ["refund"], [
        tool("request_refund", order_id="ORD-1001", reason="damaged"),
        text("Your refund is pending approval."),
    ])
    assert a.respond("My mug arrived broken, ORD-1001") == "Your refund is pending approval."
    assert json.loads(tool_results(a)[0]["content"])["status"] == "pending_human_approval"
    assert len(desk.list_pending()) == 1
    assert desk.api.store.get("ORD-1001").refunds == []   # no money until a human approves


def test_customer_id_comes_from_session_not_model(desk):
    # Alice's session asks about Bob's order; the model can't override customer_id.
    a, fake = agent(desk, ["status"], [
        tool("get_order", order_id="ORD-1003", customer_id="cust_bob"),
        text("I couldn't find that order."),
    ])
    a.respond("Status of ORD-1003?")
    res = tool_results(a)[0]
    assert res["is_error"] and "No order" in res["content"]


def test_status_intent_cannot_request_refund(desk):
    a, fake = agent(desk, ["status"], [
        tool("request_refund", order_id="ORD-1001", reason="x"),
        text("ok"),
    ])
    a.respond("Where is ORD-1001?")
    assert tool_results(a)[0]["is_error"]
    assert desk.list_pending() == []


def test_loop_is_bounded(desk):
    turns = [tool("get_order", i, order_id="ORD-1001") for i in range(MAX_TOOL_ROUNDS)] + [text("done")]
    a, fake = agent(desk, ["status"], turns)
    assert a.respond("status?") == "done"
    agent_calls = fake.calls[1:]
    assert len(agent_calls) == MAX_TOOL_ROUNDS + 1
    assert agent_calls[-1]["tool_choice"] == {"type": "none"}
    assert all(c["tool_choice"] == {"type": "auto"} for c in agent_calls[:-1])


def test_refusal_keeps_history_valid(desk):
    a, _ = agent(desk, ["other", "status"], [text("", stop="refusal"), text("hi")])
    a.respond("something odd")
    assert [m["role"] for m in a.history] == ["user", "assistant"]
    a.respond("hello")
    assert [m["role"] for m in a.history] == ["user", "assistant", "user", "assistant"]


def test_requests_use_sonnet_with_fallbacks(desk):
    a, fake = agent(desk, ["status"], [text("hi")])
    a.respond("hi")
    for c in fake.calls:
        assert c["model"] == "claude-sonnet-5-5" and c["fallbacks"] == "default"


def test_own_key_pins_public_endpoint(monkeypatch):
    from order_support.agent import make_client
    monkeypatch.setenv("ORDER_AGENT_API_KEY", "sk-test")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://elsewhere")
    c = make_client()
    assert c.api_key == "sk-test" and str(c.base_url).startswith("https://api.anthropic.com")
