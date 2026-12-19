import re

from app.schema.unified_schema import UnifiedClassificationSchema
from app.prompts.unified_prompt import UNIFIED_PROMPT
from app.agents.state import AgentState
from app.agents.session_context import format_session_context
from app.common.logger import get_logger
from app.agents.nodes.rule_classifier import rule_classify

logger = get_logger(__name__)

USER_ID_PATTERN = re.compile(r"\b(user_\d+)\b", re.IGNORECASE)
ACCOUNT_ID_PATTERN = re.compile(r"\b((?:ACC|CRD)-\d+)\b", re.IGNORECASE)
CASE_ID_PATTERN = re.compile(r"\b(CASE-[A-Z0-9-]*\d)\b", re.IGNORECASE)
TXN_ID_PATTERN = re.compile(r"\b(TXN-\d+|UTR[-\w]*\d)\b", re.IGNORECASE)
# 4 digits standing alone: not the "1007" inside ACC-1007 or TXN-9025.
CARD_LAST4_PATTERN = re.compile(r"(?<![\w-])(\d{4})(?![\w-])")


class UnifiedClassifierNode:
    """Combines Intent Classification and Entity Extraction into a single fast LLM call.
    Saves an entire LLM network roundtrip (~350ms - 1000ms latency reduction).
    """

    def __init__(self, llm):
        self.llm = llm

    def _classify_with_llm(self, state: AgentState) -> UnifiedClassificationSchema:
        structured_llm = self.llm.with_structured_output(
            UnifiedClassificationSchema, method="json_schema"
        )
        chain = UNIFIED_PROMPT | structured_llm
        return chain.invoke({
            "ticket": state["ticket"],
            "session_context": format_session_context(state),
            "history": state.get("messages", [])[-4:],
        })

    def unified_node(self, state: AgentState):
        logger.info("UnifiedClassifierNode started")
        ticket = state["ticket"]
        try:
            result = self._classify_with_llm(state)
        except Exception as e:
            # The provider can fail to produce valid JSON, time out or rate
            # limit. Never fail the chat for that: route with keyword rules
            # and keep going. Entities below come from regex either way.
            logger.warning(f"LLM classifier failed, using rule fallback: {e}")
            result = UnifiedClassificationSchema(**rule_classify(ticket))

        logger.info(
            f"UnifiedClassifierNode result: category={result.category}, "
            f"action={result.action}, tool_name={result.tool_name}"
        )

        updates = {
            "category": result.category,
            "urgency": result.urgency,
            "sentiment": result.sentiment,
            "action": result.action,
            "tool_name": result.tool_name,
            "also_tool": getattr(result, "also_tool", "none") or "none",
        }
        # "call_tool" without a tool is not runnable: answer from the knowledge base.
        if updates["action"] == "call_tool" and updates["tool_name"] == "none":
            updates["action"] = "retrieve"

        # Entity normalization & regex fallbacks
        account_id = result.account_id
        if not account_id:
            m = ACCOUNT_ID_PATTERN.search(ticket)
            if m:
                account_id = m.group(1).upper()
        if account_id:
            updates["account_id"] = str(account_id).strip().upper()

        case_id = result.case_id
        if not case_id:
            m = CASE_ID_PATTERN.search(ticket)
            if m:
                case_id = m.group(1)
        if case_id:
            updates["case_id"] = str(case_id).strip().upper()

        user_id = result.user_id
        if not user_id:
            m = USER_ID_PATTERN.search(ticket)
            if m:
                user_id = m.group(1).lower()
        if user_id:
            updates["user_id"] = str(user_id).strip().lower()

        card_last4 = result.card_last4
        if not card_last4:
            stripped = ticket.strip()
            masked_card = re.search(r"XXXX-XXXX-XXXX-(\d{4})", ticket)
            if masked_card:  # full card number masked by the guard: last 4 kept
                card_last4 = masked_card.group(1)
            elif CARD_LAST4_PATTERN.fullmatch(stripped):
                card_last4 = stripped
            elif re.search(r"last\s*4|last\s*four|ending", ticket, re.I):
                matches = list(CARD_LAST4_PATTERN.finditer(ticket))
                if matches:
                    card_last4 = matches[-1].group(1)
        if card_last4:
            updates["card_last4"] = str(card_last4).strip()

        txn_id = result.txn_id
        if not txn_id:
            m = TXN_ID_PATTERN.search(ticket)
            if m:
                txn_id = m.group(1)
        if txn_id:
            updates["txn_id"] = str(txn_id).strip().upper()

        return updates
