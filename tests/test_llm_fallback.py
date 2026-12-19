"""The chat must keep working when the LLM provider fails."""

from types import SimpleNamespace

from app.agents.graph import fallback_answer
from app.agents.nodes.rule_classifier import rule_classify
from app.agents.nodes.unified_node import UnifiedClassifierNode


class BrokenLLM:
    """Behaves like Groq returning 'Failed to generate JSON'."""

    def with_structured_output(self, *a, **k):
        return self

    def __or__(self, other):
        return self

    def __ror__(self, other):
        return self

    def invoke(self, *a, **k):
        raise RuntimeError("Error code: 400 - Failed to generate JSON")


def classify(ticket: str) -> dict:
    node = UnifiedClassifierNode(BrokenLLM())
    return node.unified_node({"ticket": ticket, "messages": []})


def test_classifier_falls_back_instead_of_crashing():
    out = classify("Please block my card ending in 4521")
    assert out["action"] == "call_tool" and out["tool_name"] == "block_card"
    assert out["card_last4"] == "4521"


def test_fallback_routes_common_intents():
    assert classify("What is my balance for ACC-1001?")["tool_name"] == "get_balance"
    assert classify("What is my balance for ACC-1001?")["account_id"] == "ACC-1001"
    assert classify("hello")["action"] == "respond"
    assert classify("someone hacked my account, this is fraud")["action"] == "escalate"
    assert classify("What are the charges for a cheque bounce?")["action"] == "retrieve"
    assert rule_classify("status of TXN-5001")["tool_name"] == "transaction_status"


def test_answer_fallback_uses_tool_result_or_docs():
    assert fallback_answer({"tool_result": {"success": False, "message": "Account not found."}}) == "Account not found."
    assert "balance: 52,000" in fallback_answer({"tool_result": {"success": True, "balance": 52000}})
    doc = SimpleNamespace(page_content="NEFT transfers settle in half-hourly batches.")
    assert "NEFT" in fallback_answer({"documents": [doc]})


def test_card_ending_without_in_is_extracted():
    assert classify("block my card ending 4521")["card_last4"] == "4521"
