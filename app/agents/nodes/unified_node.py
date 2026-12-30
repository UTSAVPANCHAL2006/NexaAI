import re

from app.schema.unified_schema import UnifiedClassificationSchema
from app.prompts.unified_prompt import UNIFIED_PROMPT
from app.agents.state import Agentstate
from app.agents.session_context import format_session_context
from app.agents.nodes.planner_node import asked_clauses
from app.agents.nodes.rule_classifier import rule_classify
from app.common.logger import get_logger
from app.common.custom_exception import CustomException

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

    def rule_fallback(self, state: Agentstate):
        """Keyword classifier, used only when the LLM call failed.

        A short reply like "water ?" answers our last question, so if the
        message has no intent of its own, classify it together with the
        customer's previous message ("recent bill payment of ACC-1012 water ?").
        "block my card" is short too, but it is a full request, so it is
        classified on its own.
        """
        ticket = state["ticket"]
        result = rule_classify(ticket)
        asks = asked_clauses(ticket)
        if result["action"] == "call_tool" and len(asks) > 1:
            # Several asks: start with the first, the planner runs the rest
            return {**result, "tool_name": asks[0][0], "also_tool": "none", "multi_step": True}
        has_own_intent = result["action"] in ("call_tool", "respond", "escalate")
        if has_own_intent or len(ticket.split()) > 4:
            return result

        earlier = [m.content for m in state.get("messages", [])[:-1] if getattr(m, "type", "") == "human"]
        if earlier:
            logger.info("UnifiedClassifierNode: short follow-up, joined with previous message")
            return rule_classify(f"{earlier[-1]} {ticket}")
        return result

    def unified_node(self, state: Agentstate):
        try:
            logger.info("UnifiedClassifierNode started")
            ticket = state["ticket"]

            # ── Step 1: One LLM call -> intent + tool + IDs ──────────────────
            try:
                structured_llm = self.llm.with_structured_output(
                    UnifiedClassificationSchema, method="json_schema"
                )

                chain = UNIFIED_PROMPT | structured_llm

                result = chain.invoke({
                    "ticket": ticket,
                    "session_context": format_session_context(state),
                    "history": state.get("messages", [])[-4:],
                })
            except Exception as e:
                # Groq can fail with "Failed to generate JSON", a timeout or a
                # rate limit. Don't crash the chat: use the keyword classifier.
                logger.warning(f"LLM classifier failed, using rule fallback: {e}")
                result = UnifiedClassificationSchema(**self.rule_fallback(state))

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
                "also_tool": result.also_tool or "none",
                "multi_step": bool(result.multi_step),
            }

            # "call_tool" with no tool can't run -> answer from knowledge base
            if updates["action"] == "call_tool" and updates["tool_name"] == "none":
                updates["action"] = "retrieve"

            # ── Step 2: Entity normalization & regex fallbacks ───────────────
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
                if masked_card:
                    # full card number was masked by PIIMasker, last 4 kept
                    card_last4 = masked_card.group(1)
                elif CARD_LAST4_PATTERN.fullmatch(stripped):
                    card_last4 = stripped
                elif re.search(r"last\s*4|last\s*four|ending", ticket, re.I):
                    matches = list(CARD_LAST4_PATTERN.finditer(ticket))
                    if matches:
                        card_last4 = matches[-1].group(1)
            if card_last4:
                updates["card_last4"] = str(card_last4).strip()

            # Customer moved to another account and did not name a card in this
            # message: forget the old card. Otherwise "block my card" after
            # switching from ACC-1002 to ACC-1001 would block ACC-1002's card.
            previous_account = state.get("account_id")
            new_account = updates.get("account_id", previous_account)
            card_in_this_message = card_last4 and str(card_last4).strip() in ticket
            if new_account != previous_account and not card_in_this_message:
                updates["card_last4"] = None

            txn_id = result.txn_id
            if not txn_id:
                m = TXN_ID_PATTERN.search(ticket)
                if m:
                    txn_id = m.group(1)
            if txn_id:
                updates["txn_id"] = str(txn_id).strip().upper()

            return updates

        except Exception as e:
            logger.error(f"Error in UnifiedClassifierNode: {str(e)}")
            raise CustomException("UnifiedClassifierNode Failed", e)
