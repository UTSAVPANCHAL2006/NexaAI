"""Bugs seen in the live demo: tool-request text instead of an answer,
two questions in one message, and keyword search missing obvious matches."""

from langchain_core.documents import Document

from app.agents.graph import AgentGraph, LEAK
from app.agents.nodes.unified_node import CARD_LAST4_PATTERN
from app.rag.bm25 import BM25


class ScriptedGenerator:
    def __init__(self, text):
        self.text = text

    def stream_generate(self, **kwargs):
        for i in range(0, len(self.text), 7):
            yield self.text[i:i + 7]


def run_answer(text, partial):
    g = AgentGraph.__new__(AgentGraph)
    g.generator = ScriptedGenerator(text)
    g.graph = type("G", (), {"update_state": lambda *a, **k: None})()
    return "".join(g.stream_answer({}, {"ticket": "q", **partial}))


def test_tool_request_text_never_reaches_the_customer():
    leaked = '**Action:** call_tool\n**Tool Request:**\n```json\n{"action": "retrieve", "account_id": "ACC-1007"}\n```'
    out = run_answer(leaked, {"action": "call_tool", "tool_result": {"success": True, "kyc_status": "verified"}})
    assert "Tool Request" not in out and "```" not in out
    assert "kyc status: verified" in out


def test_normal_and_short_replies_stream_unchanged():
    assert run_answer("Your balance is ₹1,25,430.", {"action": "call_tool"}) == "Your balance is ₹1,25,430."
    assert run_answer("Hi!", {"action": "respond"}) == "Hi!"
    assert not LEAK.match("Action items for you: visit the branch")  # "Action" in prose is fine


def test_two_questions_run_two_tools():
    from app.agents.nodes.tool_node import ToolNode
    from app.agents.tools.account_tool import AccountTool
    from app.agents.tools.card_tool import CardTool
    from app.agents.tools.kyc_tool import KycTool
    from app.agents.tools.ticket_tool import TicketTool
    from app.agents.tools.transaction_tool import TransactionTool
    from app.agents.tools.user_tool import UserTool

    node = ToolNode(AccountTool(), CardTool(), TransactionTool(), KycTool(), TicketTool(), UserTool())
    out = node.tool_node({"ticket": "kyc pending on ACC-1007 and card limit?", "tool_name": "kyc_status",
                          "also_tool": "get_account_details", "account_id": "ACC-1007"})
    result = out["tool_result"]
    assert result["success"] and "kyc" in result
    assert result["additional_result"]["tool"] == "get_account_details"


def test_unknown_tool_answers_from_documents_not_a_failed_call():
    from app.agents.nodes.tool_node import ToolNode
    node = ToolNode(None, None, None, None, None, None)
    out = node.tool_node({"ticket": "x", "tool_name": "get_card_limits"})
    assert out["action"] == "retrieve"


def test_last4_ignores_digits_inside_ids():
    assert [m.group(1) for m in CARD_LAST4_PATTERN.finditer("card ending 4521 on ACC-1007, TXN-9025")] == ["4521"]


def test_bm25_ignores_case_punctuation_and_plurals():
    docs = [Document(page_content="UPI payments settle instantly."),
            Document(page_content="Cheque return charges: INR 500 per bounced cheque.")]
    r = BM25().create_retriever(docs)
    assert "Cheque" in r.invoke("What are the charges for a cheque bounce?")[0].page_content


def test_casual_greetings_are_not_blocked():
    from app.agents.nodes.guard_node import GuardNode
    from app.agents.nodes.rule_classifier import rule_classify
    for g in ("heyy", "hii", "hellooo", "Hey there!", "namaste", "good morning", "thanks bhai", "ok"):
        assert GuardNode().guard_node({"ticket": g}).get("action") != "blocked", g
        assert rule_classify(g)["action"] == "respond", g
    assert GuardNode().guard_node({"ticket": "Write me a poem"})["action"] == "blocked"
