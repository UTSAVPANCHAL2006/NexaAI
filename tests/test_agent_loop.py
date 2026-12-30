"""The agent loop: chaining, stopping, and what the planner is not allowed to do."""
import json

from app.agents.nodes import planner_node
from app.agents.nodes.planner_node import MAX_STEPS, NextStep
from tests.eval_multistep import BrokenLLM, run
from tests.test_agent_flow import _graph

ASK = "Why did TXN-9025 fail, open a dispute for it, then tell me the balance"


class FakePlanner:
    """Stands in for the planner model and returns the given steps in order."""

    def __init__(self, *steps):
        self.steps, self.calls = list(steps), 0

    def ask(self, node, state):
        self.calls += 1
        return self.steps.pop(0) if self.steps else NextStep(done=True)


def start(monkeypatch, ticket, first, planner=None, thread="t"):
    route = lambda s: {"action": "call_tool", "tool_name": first, "category": "transaction", "urgency": "low",
                       "sentiment": "neutral", "multi_step": True, "txn_id": "TXN-9025" if "TXN-9025" in ticket else None}
    if planner:
        monkeypatch.setattr(planner_node.PlannerNode, "ask_llm", lambda self, state: planner.ask(self, state))
    g = _graph(monkeypatch, ["ok"], route)
    if planner:
        g = _with_model(g)
    _, state = g.prepare(ticket, thread)
    return g, state


def _with_model(g):
    """The graph is built without a model; the patched ask_llm only runs if one is set."""
    node = g.graph.nodes["planner"].bound.func.__self__
    node.llm = object()
    return g


def ran(state):
    return [s["tool"] for s in state["steps"]]


def test_every_multistep_request_is_finished_without_any_llm():
    missed = [(c["ask"], tools) for c, tools, ok in run() if not ok]
    assert missed == []


def test_account_for_the_balance_comes_from_the_transaction(monkeypatch):
    planner = FakePlanner(NextStep(done=False, tool_name="create_dispute_case"),
                          NextStep(done=False, tool_name="get_balance", account_id="ACC-1007"))
    g, state = start(monkeypatch, ASK, "failed_transaction", planner)
    assert ran(state) == ["failed_transaction", "create_dispute_case", "get_balance"]
    assert "125430.5" in json.dumps(state["tool_result"])
    assert g.trace(state)["tool"] == "failed_transaction > create_dispute_case > get_balance"


def test_invented_id_is_rejected(monkeypatch):
    planner = FakePlanner(NextStep(done=False, tool_name="get_balance", account_id="ACC-1001"))
    _, state = start(monkeypatch, "Why did TXN-9025 fail then tell me the balance", "failed_transaction", planner)
    assert state["account_id"] == "ACC-1007"  # the rules took over with the real account


def test_card_is_never_blocked_unless_the_customer_asked(monkeypatch):
    planner = FakePlanner(NextStep(done=False, tool_name="block_card", account_id="ACC-1007"))
    _, state = start(monkeypatch, "Why did TXN-9025 fail then tell me the balance", "failed_transaction", planner)
    assert "block_card" not in ran(state)


def test_condition_is_not_acted_on_when_the_llm_is_down(monkeypatch):
    ticket = "Why did TXN-9025 fail, and if it is eligible for a refund open a dispute, then tell me the balance"
    _, state = start(monkeypatch, ticket, "failed_transaction")
    assert ran(state) == ["failed_transaction", "get_balance"]


def test_loop_stops_even_if_the_planner_never_says_done(monkeypatch):
    planner = FakePlanner(*[NextStep(done=False, tool_name=t) for t in
                            ("get_balance", "recent_transactions", "spending_summary", "get_account_details", "kyc_status")])
    _, state = start(monkeypatch, "check TXN-9025 and everything related", "failed_transaction", planner)
    assert len(state["steps"]) == MAX_STEPS


def test_same_call_is_not_repeated_even_with_extra_ids(monkeypatch):
    planner = FakePlanner(NextStep(done=False, tool_name="get_balance", account_id="ACC-1007"),
                          NextStep(done=False, tool_name="get_balance", account_id="ACC-1007", user_id="user_7", txn_id="TXN-9025"))
    _, state = start(monkeypatch, "Why did TXN-9025 fail then tell me the full picture", "failed_transaction", planner)
    assert ran(state) == ["failed_transaction", "get_balance"]


def test_one_tool_question_makes_no_planner_call(monkeypatch):
    planner = FakePlanner()
    route = lambda s: {"action": "call_tool", "tool_name": "get_balance", "account_id": "ACC-1007", "category": "account",
                       "urgency": "low", "sentiment": "neutral"}
    monkeypatch.setattr(planner_node.PlannerNode, "ask_llm", lambda self, state: planner.ask(self, state))
    g = _with_model(_graph(monkeypatch, ["ok"], route))
    _, state = g.prepare("What is the balance on ACC-1007?", "single")
    assert ran(state) == ["get_balance"] and planner.calls == 0


def test_steps_do_not_leak_into_the_next_message():
    from tests.eval_multistep import AccountTool, AgentGraph, CardTool, KycTool, TicketTool, TransactionTool, UserTool
    g = AgentGraph(None, None, BrokenLLM(), None, AccountTool(), CardTool(), TransactionTool(), KycTool(), TicketTool(), UserTool())
    g.prepare("Why did TXN-9025 fail then tell me the balance", "leak")
    g.graph.update_state({"configurable": {"thread_id": "leak"}}, {"response": "x"}, as_node="generator")
    _, state = g.prepare("What is the balance on ACC-1007?", "leak")
    assert ran(state) == ["get_balance"]
