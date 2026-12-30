"""State shared by every node of the graph, checkpointed per thread_id."""

from typing import Annotated

from langchain_core.documents import Document
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


class Agentstate(TypedDict):
    # Conversation
    messages: Annotated[list[BaseMessage], add_messages]  # appended, never overwritten
    ticket: str            # the current message, PII already masked
    pii_masked: list[str]  # kinds of PII removed from ticket, e.g. ["card", "otp"]

    # Classifier output
    category: str   # account | card | transaction | kyc | dispute | charges | fraud | general
    urgency: str
    sentiment: str
    action: str     # retrieve | call_tool | clarify | escalate | respond | blocked
    tool_name: str
    also_tool: str  # second tool when one message asks for two kinds of live data

    # Entities, carried across turns so "block my card" knows which account
    account_id: str | None
    case_id: str | None
    user_id: str | None
    card_last4: str | None
    txn_id: str | None

    # Agent loop
    multi_step: bool     # the message needs more than one tool
    steps: list[dict]    # tools run for this message: {tool, ok, ids, result}
    next_node: str       # planner's decision: tool | generator

    # Evidence for the generator
    documents: list[Document]
    tool_result: dict
    response: str
