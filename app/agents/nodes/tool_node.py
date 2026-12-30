from app.agents.state import Agentstate
from app.agents.tools.account_tool import AccountTool
from app.agents.tools.card_tool import CardTool
from app.agents.tools.transaction_tool import TransactionTool
from app.agents.tools.kyc_tool import KycTool
from app.agents.tools.ticket_tool import TicketTool
from app.agents.tools.user_tool import UserTool
from app.common.logger import get_logger
from app.common.custom_exception import CustomException

logger = get_logger(__name__)

REQUIRED_IDS: dict[str, tuple[str, str]] = {
    "get_balance": (
        "account_id",
        "Please share your account ID (e.g. ACC-1001).",
    ),
    "get_account_details": (
        "account_id",
        "Please share your account ID (e.g. ACC-1001).",
    ),
    "recent_transactions": (
        "account_id",
        "Please share your account ID (e.g. ACC-1001).",
    ),
    "spending_summary": (
        "account_id",
        "Please share your account ID (e.g. ACC-1001).",
    ),
    "check_case_status": (
        "case_id",
        "Please share your case ID (e.g. CASE-3001).",
    ),
    "get_case": (
        "case_id",
        "Please share your case ID (e.g. CASE-3001).",
    ),
    "check_ticket_status": (
        "case_id",
        "Please share your case ID (e.g. CASE-3001).",
    ),
    "get_ticket": (
        "case_id",
        "Please share your case ID (e.g. CASE-3001).",
    ),
    "get_user": (
        "user_id",
        "Please share your customer ID (e.g. user_7).",
    ),
    "kyc_status": (
        "user_id",
        "Please share your customer ID (e.g. user_7).",
    ),
    "missing_kyc_documents": (
        "user_id",
        "Please share your customer ID (e.g. user_7).",
    ),
    "kyc_verification_status": (
        "user_id",
        "Please share your customer ID (e.g. user_7).",
    ),
    "transaction_lookup": (
        "txn_id",
        "Please share transaction ID (e.g. TXN-9001) or UTR reference.",
    ),
    "transaction_status": (
        "txn_id",
        "Please share transaction ID (e.g. TXN-9001) or UTR reference.",
    ),
    "failed_transaction": (
        "txn_id",
        "Please share the failed transaction ID or UTR.",
    ),
    "pending_transaction": (
        "txn_id",
        "Please share the pending transaction ID or UTR.",
    ),
    "duplicate_transaction": (
        "txn_id",
        "Please share the transaction ID or UTR to check duplicates.",
    ),
    "create_dispute_case": (
        "user_id",
        "Please share your customer ID to create a dispute case.",
    ),
}


def normalize_id(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = str(value).strip()
    return stripped or None


def card_ref(state: Agentstate):
    card_id = None
    card_last4 = normalize_id(state.get("card_last4"))
    # account_id can also hold a card ID (CRD-7007): the classifier puts both there
    account_or_card = normalize_id(state.get("account_id"))
    if account_or_card and account_or_card.upper().startswith("CRD-"):
        card_id = account_or_card
    return card_id, card_last4


class ToolNode:

    def search_docs(self, state: Agentstate):
        """Policy documents for this message. Used even when we must ask for an
        ID: "my UPI failed, when do I get my money back?" has a policy answer
        (refund timeline) before we know which transaction it was."""
        if not self.retriever or not state.get("ticket"):
            return []
        try:
            return self.retriever.similarity_search(state["ticket"])
        except Exception as ex:
            logger.warning(f"ToolNode document search failed: {ex}")
            return []

    def ask_for(self, message: str, state: Agentstate):
        return {
            "tool_result": {"success": False, "needs_clarification": True, "message": message},
            "action": "clarify",
            "documents": self.search_docs(state),
        }

    def resolve_user_id(self, state: Agentstate) -> str | None:
        uid = normalize_id(state.get("user_id"))
        if uid:
            return uid.lower()
        # A transaction belongs to one customer: "dispute TXN-9025" needs no extra question.
        txn = normalize_id(state.get("txn_id"))
        if txn and getattr(self, "transaction_tool", None) is not None:
            try:
                found = self.transaction_tool.transaction_lookup(txn) or {}
            except Exception:
                found = {}
            t = found.get("transaction") or {}
            if t.get("customer_id"):
                return str(t["customer_id"]).strip().lower()
        acc = normalize_id(state.get("account_id"))
        if acc and acc.upper().startswith("ACC-"):
            details = self.account_tool.get_account_details(acc)
            if details.get("success"):
                linked = details.get("account", {}).get("user_id")
                if linked:
                    return str(linked).strip().lower()
        return None

    def __init__(self, account_tool: AccountTool, card_tool: CardTool, transaction_tool: TransactionTool, kyc_tool: KycTool, ticket_tool: TicketTool, user_tool: UserTool, retriever=None):
        self.account_tool = account_tool
        self.card_tool = card_tool
        self.transaction_tool = transaction_tool
        self.kyc_tool = kyc_tool
        self.ticket_tool = ticket_tool
        self.user_tool = user_tool
        self.retriever = retriever

    @staticmethod
    def session_account(state: Agentstate) -> str | None:
        acc = normalize_id(state.get("account_id"))
        return acc.upper() if acc and acc.upper().startswith("ACC-") else None

    def resolve_card_ref(self, state: Agentstate):
        card_id, card_last4 = card_ref(state)
        if card_id or card_last4:
            return card_id, card_last4, None

        acc = normalize_id(state.get("account_id"))
        if acc and acc.upper().startswith("ACC-"):
            linked = self.card_tool.cards_for_account(acc)
            if len(linked) == 1:
                return linked[0]["card_id"], linked[0]["last4"], None
            if len(linked) > 1:
                active = [c for c in linked if c.get("status") == "active"]
                if len(active) == 1:
                    return active[0]["card_id"], active[0]["last4"], None
                last4s = ", ".join(c["last4"] for c in linked)
                return None, None, {
                    "success": False,
                    "needs_clarification": True,
                    "message": (
                        f"Account {acc} has multiple cards (ending {last4s}). "
                        "Please tell me which card last 4 digits to use."
                    ),
                    "linked_cards": linked,
                }
        return None, None, None


    def tool_node(self, state: Agentstate):
        """Runs the classifier's tool, plus also_tool when one message asked
        for two kinds of live data ("KYC pending on ACC-1007, and card limit?")."""
        earlier = list(state.get("steps") or [])
        if earlier:
            return self._later_step(state, earlier)

        out = self._run_tool(state)
        steps = [self._step(state, state.get("tool_name"), out.get("tool_result"))]
        also = (state.get("also_tool") or "none").strip()
        if also not in ("", "none", state.get("tool_name")) and out.get("action") != "clarify":
            extra = self._run_tool({**state, "tool_name": also})
            extra_result = extra.get("tool_result") or {}
            if extra_result and not extra_result.get("unknown_tool"):
                out["tool_result"] = {**(out.get("tool_result") or {}),
                                      "additional_result": {"tool": also, **extra_result}}
                steps.append(self._step(state, also, extra_result))
        return {**out, "steps": steps, **self._ids_from(state, steps)}

    def _later_step(self, state: Agentstate, earlier: list[dict]):
        """A step chosen by the planner. Its result is added to the first one, and
        a failure is reported in the answer instead of dropping what already worked."""
        tool_name = state["tool_name"]
        try:
            result = dict(self._run_tool({**state, "documents": state.get("documents") or []}).get("tool_result") or {})
        except Exception as e:
            logger.warning(f"Agent step {tool_name} failed: {e}")
            result = {"success": False, "message": f"I could not complete this part: {tool_name.replace('_', ' ')}."}
        result.setdefault("success", not result.get("needs_clarification"))

        steps = earlier + [self._step(state, tool_name, result)]
        combined = dict(state.get("tool_result") or {})
        combined["additional_results"] = (combined.get("additional_results") or []) + [{"tool": tool_name, **result}]
        return {"tool_result": combined, "action": "call_tool", "steps": steps, **self._ids_from(state, steps)}

    @staticmethod
    def _step(state: Agentstate, tool_name: str, result: dict | None):
        result = result or {}
        return {
            "tool": tool_name,
            "ok": bool(result.get("success")),
            "ids": {f: state.get(f) for f in ("account_id", "user_id", "txn_id", "case_id", "card_last4")},
            "result": {k: v for k, v in result.items() if k != "additional_result"},
        }

    @staticmethod
    def _ids_from(state: Agentstate, steps: list[dict]):
        """IDs the next step can use. A transaction result names its account, and that
        account wins over one left from an earlier question, unless the customer typed one."""
        def record_in(value):
            if isinstance(value, dict):
                if value.get("account_id") and value.get("customer_id"):
                    return value
                value = list(value.values())
            if isinstance(value, list):
                return next((r for r in map(record_in, value) if r), None)
            return None

        source = next((r for r in (record_in(s["result"]) for s in reversed(steps) if s["ok"]) if r), {})
        ticket = str(state.get("ticket") or "").upper()
        found = {}
        if source.get("account_id") and "ACC-" not in ticket:
            found["account_id"] = source["account_id"]
        if source.get("customer_id") and "USER_" not in ticket:
            found["user_id"] = source["customer_id"]
        return found

    def _run_tool(self, state: Agentstate):
        try:
            tool_name = state["tool_name"]
            if tool_name == "check_ticket_status":
                tool_name = "check_case_status"
            elif tool_name == "get_ticket":
                tool_name = "get_case"
            logger.info(f"ToolNode executing: {tool_name}")

            card_id, card_last4, card_clarify = None, None, None
            if tool_name in (
                "card_status",
                "block_card",
                "report_lost_stolen",
                "card_replacement",
            ):
                card_id, card_last4, card_clarify = self.resolve_card_ref(state)
                if card_clarify:
                    logger.info(f"ToolNode {tool_name}: multiple cards on account")
                    return {"tool_result": card_clarify, "action": "clarify"}
                if not card_id and not card_last4:
                    logger.info(f"ToolNode skipped {tool_name}: missing card reference")
                    return self.ask_for(
                        "Please share your card last 4 digits (e.g. 4521), card ID (CRD-7007), or the account ID we discussed earlier.",
                        state,
                    )

            if tool_name in REQUIRED_IDS:
                field, clarify_message = REQUIRED_IDS[tool_name]
                if field == "user_id" and tool_name in (
                    "kyc_status",
                    "missing_kyc_documents",
                    "kyc_verification_status",
                    "get_user",
                    "create_dispute_case",
                ):
                    if self.resolve_user_id(state) is None:
                        logger.info(f"ToolNode skipped {tool_name}: missing user_id")
                        return self.ask_for(clarify_message, state)
                elif normalize_id(state.get(field)) is None:
                    logger.info(f"ToolNode skipped {tool_name}: missing {field}")
                    return self.ask_for(clarify_message, state)

            if tool_name == "get_balance":
                result = self.account_tool.get_balance(state["account_id"])
                if result.get("success"):
                    linked = self.card_tool.cards_for_account(state["account_id"])
                    if linked:
                        result["linked_cards"] = linked

            elif tool_name == "get_account_details":
                result = self.account_tool.get_account_details(state["account_id"])
                if result.get("success"):
                    linked = self.card_tool.cards_for_account(state["account_id"])
                    if linked:
                        result["linked_cards"] = linked

            elif tool_name == "recent_transactions":
                result = self.account_tool.recent_transactions(state["account_id"])

            elif tool_name == "spending_summary":
                result = self.account_tool.spending_summary(state["account_id"])

            elif tool_name == "card_status":
                if card_id is None and card_last4 is None:
                    card_id, card_last4, clarify = self.resolve_card_ref(state)
                    if clarify:
                        return {"tool_result": clarify, "action": "clarify"}
                result = self.card_tool.card_status(card_id=card_id, card_last4=card_last4, account_id=self.session_account(state))

            elif tool_name == "block_card":
                if card_id is None and card_last4 is None:
                    card_id, card_last4, clarify = self.resolve_card_ref(state)
                    if clarify:
                        return {"tool_result": clarify, "action": "clarify"}
                result = self.card_tool.block_card(card_id=card_id, card_last4=card_last4, account_id=self.session_account(state))

            elif tool_name == "report_lost_stolen":
                if card_id is None and card_last4 is None:
                    card_id, card_last4, clarify = self.resolve_card_ref(state)
                    if clarify:
                        return {"tool_result": clarify, "action": "clarify"}
                result = self.card_tool.report_lost_stolen(card_id=card_id, card_last4=card_last4, account_id=self.session_account(state))

            elif tool_name == "card_replacement":
                if card_id is None and card_last4 is None:
                    card_id, card_last4, clarify = self.resolve_card_ref(state)
                    if clarify:
                        return {"tool_result": clarify, "action": "clarify"}
                result = self.card_tool.card_replacement(card_id=card_id, card_last4=card_last4, account_id=self.session_account(state))

            elif tool_name == "transaction_lookup":
                txn_id = state.get("txn_id")
                result = self.transaction_tool.transaction_lookup(
                    txn_id=txn_id if txn_id and txn_id.upper().startswith("TXN-") else None,
                    utr=txn_id if txn_id and not str(txn_id).upper().startswith("TXN-") else None,
                )

            elif tool_name == "transaction_status":
                txn_id = state.get("txn_id")
                result = self.transaction_tool.transaction_status(
                    txn_id=txn_id if txn_id and txn_id.upper().startswith("TXN-") else None,
                    utr=txn_id if txn_id and not str(txn_id).upper().startswith("TXN-") else None,
                )

            elif tool_name == "failed_transaction":
                txn_id = state.get("txn_id")
                result = self.transaction_tool.failed_transaction(
                    txn_id=txn_id if txn_id and txn_id.upper().startswith("TXN-") else None,
                    utr=txn_id if txn_id and not str(txn_id).upper().startswith("TXN-") else None,
                )

            elif tool_name == "pending_transaction":
                txn_id = state.get("txn_id")
                result = self.transaction_tool.pending_transaction(
                    txn_id=txn_id if txn_id and txn_id.upper().startswith("TXN-") else None,
                    utr=txn_id if txn_id and not str(txn_id).upper().startswith("TXN-") else None,
                )

            elif tool_name == "duplicate_transaction":
                txn_id = state.get("txn_id")
                result = self.transaction_tool.duplicate_transaction(
                    txn_id=txn_id if txn_id and txn_id.upper().startswith("TXN-") else None,
                    utr=txn_id if txn_id and not str(txn_id).upper().startswith("TXN-") else None,
                )

            elif tool_name == "kyc_status":
                result = self.kyc_tool.kyc_status(self.resolve_user_id(state))

            elif tool_name == "missing_kyc_documents":
                result = self.kyc_tool.missing_kyc_documents(self.resolve_user_id(state))

            elif tool_name == "kyc_verification_status":
                result = self.kyc_tool.kyc_verification_status(self.resolve_user_id(state))

            elif tool_name == "check_case_status":
                result = self.ticket_tool.check_ticket_status(
                    state["case_id"]
                )

            elif tool_name == "get_case":
                result = self.ticket_tool.get_tickets(
                    state["case_id"]
                )

            elif tool_name == "create_dispute_case":
                result = self.ticket_tool.create_dispute_case(
                    self.resolve_user_id(state),
                    account_id=state.get("account_id"),
                    txn_id=state.get("txn_id"),
                )

            elif tool_name == "get_user":
                result = self.user_tool.get_user(self.resolve_user_id(state))

            else:
                # Not a tool we have (or "none"): answer from the knowledge base
                # instead of handing the generator a failed tool call to explain.
                logger.warning(f"ToolNode encountered unknown tool: {tool_name}")
                return {"tool_result": {"unknown_tool": True}, "action": "retrieve", "documents": self.search_docs(state)}

            logger.info(f"ToolNode result success: {result.get('success', False)}")
            if result.get("needs_clarification"):
                return {"tool_result": result, "action": "clarify", "documents": []}
            return {
                "tool_result": result,
                "documents": self.search_docs(state),
            }

        except Exception as e:
            logger.error(f"Error in ToolNode executing {state.get('tool_name')}: {str(e)}")
            raise CustomException("ToolNode Failed", e)
