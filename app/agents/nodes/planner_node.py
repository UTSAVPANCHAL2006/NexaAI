"""The agent loop: after a tool runs, read its result and decide what to do next.

classifier -> tool -> planner -> tool -> planner -> ... -> generator

The LLM chooses the next step. Code decides what it is allowed to do:
  - at most MAX_STEPS tools per message, and never the same call twice
  - every ID must come from the customer, the session or an earlier tool result
  - a tool that changes data runs only if the customer asked for that change
If the LLM fails, the remaining asks are worked out with keyword rules.
"""
import json
import re
from typing import Optional

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field

from app.agents.nodes.rule_classifier import rule_classify
from app.agents.nodes.tool_node import REQUIRED_IDS
from app.agents.state import Agentstate
from app.common.logger import get_logger
from app.schema.unified_schema import ToolName

logger = get_logger(__name__)

MAX_STEPS = 4
ID_FIELDS = ("account_id", "user_id", "txn_id", "case_id", "card_last4")

# Tool that changes data -> words the customer must have used to ask for it
MUTATING_TOOLS = {
    "block_card": r"block|freeze|band k|lost|stolen|chori|kho g",
    "report_lost_stolen": r"lost|stolen|chori|kho g",
    "card_replacement": r"replace|new card|naya card",
    "create_dispute_case": r"dispute|complain|raise|open .*case|case .*(open|khol)|shikayat",
}
# Both leave the card blocked, so doing one covers the other
SAME_EFFECT = ({"block_card", "report_lost_stolen"},)

CLAUSE_SPLIT = re.compile(r"[,;.?!\n]+|\b(?:and then|and|then|also|after that|aur|phir|fir|uske baad)\b", re.IGNORECASE)
# "what is the balance of that account" is about the customer's data, not a policy question
THAT_ACCOUNT = re.compile(r"\b(?:that|this|same) (account|card)\b", re.IGNORECASE)
CONDITION = re.compile(r"\b(if|agar)\b", re.IGNORECASE)

PLANNER_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are the planning step of a banking support agent. Tools have already run for the
customer's message. Read their results and decide the NEXT tool, or set done=true.

Rules:
- done=true as soon as every part of the message is covered by the results.
- Use IDs found in the results. Example: a transaction result has account_id and customer_id,
  so a balance question about that payment uses that account_id.
- Never invent an ID. Never repeat a tool with the same IDs.
- If the customer set a condition ("if it is eligible, open a dispute"), check it against the
  results first and only then act.
- Only use block_card, report_lost_stolen, card_replacement or create_dispute_case when the
  customer asked for exactly that.
- reason: one short sentence."""),
    ("human", """Customer message: {ticket}
Known IDs: {ids}
Tools already run, with results: {steps}"""),
])


class NextStep(BaseModel):
    done: bool = Field(description="True when nothing more is needed")
    tool_name: ToolName = Field(default="none", description="The next tool; none when done")
    account_id: Optional[str] = None
    user_id: Optional[str] = None
    txn_id: Optional[str] = None
    case_id: Optional[str] = None
    card_last4: Optional[str] = None
    reason: str = Field(default="", description="One short sentence")


def asked_clauses(ticket: str) -> list[tuple[str, str]]:
    """The separate asks in one message, as (tool, clause), in the order asked."""
    found = []
    for clause in CLAUSE_SPLIT.split(ticket or ""):
        if len(clause.split()) < 2:
            continue
        result = rule_classify(THAT_ACCOUNT.sub(r"my \1", clause))
        tool = result.get("tool_name")
        if result.get("action") == "call_tool" and tool != "none" and tool not in [t for t, _ in found]:
            found.append((tool, clause.strip()))
    return found


def is_covered(tool: str, steps: list[dict]) -> bool:
    done = {s["tool"] for s in steps}
    return tool in done or any(tool in group and group & done for group in SAME_EFFECT)


def remaining_asks(state: Agentstate) -> list[tuple[str, str]]:
    steps = state.get("steps") or []
    return [(tool, clause) for tool, clause in asked_clauses(state["ticket"]) if not is_covered(tool, steps)]


def needs_planning(state: Agentstate) -> bool:
    """Skips the extra LLM call for a normal one-tool question."""
    if state.get("action") != "call_tool" or not state.get("steps"):
        return False
    if (state.get("tool_result") or {}).get("unknown_tool"):
        return False
    if len(state["steps"]) >= MAX_STEPS:
        return False
    if remaining_asks(state):
        return True
    return bool(state.get("multi_step")) and len(asked_clauses(state["ticket"])) < 2


def after_tool(state: Agentstate) -> str:
    return "planner" if needs_planning(state) else "generator"


class PlannerNode:

    def __init__(self, llm):
        self.llm = llm

    def ask_llm(self, state: Agentstate) -> NextStep:
        chain = PLANNER_PROMPT | self.llm.with_structured_output(NextStep, method="json_schema")
        return chain.invoke({
            "ticket": state["ticket"],
            "ids": {f: state.get(f) for f in ID_FIELDS if state.get(f)},
            "steps": json.dumps(state["steps"], default=str)[:6000],
        })

    def ask_rules(self, state: Agentstate) -> NextStep:
        for tool, clause in remaining_asks(state):
            # A keyword rule cannot judge "if it is eligible ...", so it never acts on one
            if tool in MUTATING_TOOLS and CONDITION.search(clause):
                continue
            return NextStep(done=False, tool_name=tool, reason="next ask in the message (rules)")
        return NextStep(done=True, reason="nothing left (rules)")

    def problem_with(self, step: NextStep, state: Agentstate) -> str:
        """Why this step may not run, or '' if it may."""
        if step.tool_name == "none":
            return "no tool chosen"

        known = " ".join([state["ticket"], json.dumps(state["steps"], default=str),
                          *(str(state.get(f) or "") for f in ID_FIELDS)]).upper()
        for field in ID_FIELDS:
            value = getattr(step, field)
            if value and not re.search(rf"(?<![A-Z0-9]){re.escape(str(value).upper())}(?![A-Z0-9])", known):
                return f"{field} {value} is not in the message or any result"

        asked_for = MUTATING_TOOLS.get(step.tool_name)
        if asked_for and not re.search(asked_for, state["ticket"], re.IGNORECASE):
            return f"customer did not ask for {step.tool_name}"
        if asked_for and is_covered(step.tool_name, state["steps"]):
            return f"{step.tool_name} already done"

        if any(self.same_call(step, state, earlier) for earlier in state["steps"]):
            return "same call already made"
        return ""

    @staticmethod
    def same_call(step: NextStep, state: Agentstate, earlier: dict) -> bool:
        """Same tool on the same record. Only the ID the tool looks up counts: the
        planner may add others, and that does not make it a new question."""
        if step.tool_name != earlier["tool"]:
            return False
        if step.card_last4 and earlier["ids"].get("card_last4") not in (None, step.card_last4):
            return False  # another card on the same account
        field = REQUIRED_IDS.get(step.tool_name, ("account_id", ""))[0]
        return (getattr(step, field) or state.get(field)) == (earlier["ids"].get(field) or state.get(field))

    def planner_node(self, state: Agentstate):
        step = None
        if self.llm is not None:
            try:
                step = self.ask_llm(state)
                problem = "" if step.done else self.problem_with(step, state)
                if problem:
                    logger.warning(f"Planner step rejected: {problem}")
                    step = None
            except Exception as e:
                logger.warning(f"Planner LLM failed, using rules: {e}")
        if step is None:
            step = self.ask_rules(state)
            if not step.done and self.problem_with(step, state):
                step = NextStep(done=True, reason="no safe next step")

        logger.info(f"Planner: done={step.done} tool={step.tool_name} reason={step.reason}")
        if step.done:
            return {"next_node": "generator"}
        ids = {f: str(getattr(step, f)) for f in ID_FIELDS if getattr(step, f)}
        return {"next_node": "tool", "tool_name": step.tool_name, "also_tool": "none", **ids}


def after_planner(state: Agentstate) -> str:
    return state.get("next_node") or "generator"
