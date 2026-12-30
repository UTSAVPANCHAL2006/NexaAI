from app.common.logger import get_logger
from app.agents.nodes.guard_node import SCOPE_REPLY

logger = get_logger(__name__)

# Used when the generator LLM is down, or when it writes a tool request
# ("Action: call_tool ...") instead of a reply.
# The tool / retriever already ran, so we answer from that data directly.
# No LLM needed.

GREETING_REPLY = (
    "Hello! I'm NexaBank's support assistant. I can check balances and recent transactions, "
    "block or replace a card, explain failed, pending or duplicate payments, check KYC, "
    "open or track a dispute, and answer policy questions like charges or NEFT vs RTGS. "
    "Try: \"What's the balance on ACC-1007?\""
)
ESCALATE_REPLY = (
    "I've flagged this as urgent for a banking specialist. If you suspect fraud, block your "
    "card now (tell me the last 4 digits) and do not share any OTP or PIN with anyone."
)
PII_ONLY_REPLY = (
    "How can I help? I can check your KYC status and missing documents, your balance, "
    "a card or a transaction. Share your customer ID (e.g. user_4) or account ID (e.g. ACC-1007)."
)
TROUBLE_REPLY = (
    "I'm having trouble reaching the assistant right now. "
    "Please try again in a moment, or ask about your balance, card, KYC or a transaction."
)

# Keys that are internal flags, not facts for the customer
SKIP_KEYS = ("success", "message", "mutation", "needs_clarification", "additional_result", "unknown_tool")
# For lists of rows (transactions, cards) show only these columns
ROW_KEYS = ("txn_id", "card_id", "last4", "amount", "status", "merchant_name",
            "channel", "type", "daily_atm_limit", "international_enabled")


class FallbackAnswer:

    def format_value(self, value):
        if isinstance(value, bool):
            return "yes" if value else "no"

        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, (int, float)):
            return f"{value:,}"  # 52000 -> 52,000

        if isinstance(value, list):
            if not value:
                return "none"
            if all(isinstance(v, dict) for v in value):
                rows = []
                for row in value[:5]:
                    parts = [f"{k.replace('_', ' ')} {self.format_value(x)}" for k, x in row.items() if k in ROW_KEYS]
                    if parts:
                        rows.append("; ".join(parts))
                return " | ".join(rows)
            return ", ".join(str(v).replace("_", " ") for v in value)

        # "card_blocked" -> "card blocked"
        if isinstance(value, str) and "_" in value and " " not in value:
            return value.replace("_", " ")
        return str(value)

    def format_facts(self, result: dict):
        parts = []
        for key, value in result.items():
            if key in SKIP_KEYS or value is None:
                continue
            if isinstance(value, dict):
                parts.append(self.format_facts(value))
            else:
                parts.append(f"{key.replace('_', ' ')}: {self.format_value(value)}")
        return "; ".join(p for p in parts if p)

    def policy_snippet(self, text: str, question: str, limit: int = 300):
        """The one or two lines of a policy chunk that share the most words with the question."""
        words = {w for w in question.lower().split() if len(w) > 3}
        lines = [" ".join(line.strip("-*# ").split()) for line in text.splitlines() if len(line.strip()) > 20]
        if not lines:
            return ""
        best = max(range(len(lines)), key=lambda i: len(words & set(lines[i].lower().split())))
        # An FAQ question matches best, but the customer needs the answer under it
        if lines[best].endswith("?") and best + 1 < len(lines):
            best += 1
        return lines[best][:limit]

    def build_answer(self, partial: dict):
        try:
            action = partial.get("action")
            logger.info(f"FallbackAnswer used for action={action}")

            if action == "respond":
                return GREETING_REPLY
            if action == "escalate":
                return ESCALATE_REPLY
            if action == "out_of_scope":
                return SCOPE_REPLY

            # Step 1: answer from the tool result
            result = {k: v for k, v in (partial.get("tool_result") or {}).items() if k != "unknown_tool"}
            first_extra = result.pop("additional_result", None)
            later = result.pop("additional_results", None) or []
            if result:
                lines = []
                if result.get("message"):
                    lines.append(str(result["message"]))

                facts = self.format_facts(result)
                if facts and not result.get("needs_clarification"):
                    lines.append(f"Here is what I found: {facts}.")

                # also_tool, then every later step of the agent loop
                for extra in [first_extra, *later]:
                    if isinstance(extra, dict):
                        text = str(extra.get("message") or "") if not extra.get("success", True) else self.format_facts(extra)
                        if text:
                            lines.append(f"Also: {text.rstrip('.')}.")

                # We had to ask for an ID: still share the matching policy line
                docs = partial.get("documents") or []
                if result.get("needs_clarification") and docs and partial.get("action") == "clarify":
                    policy = self.policy_snippet(docs[0].page_content, partial.get("ticket", ""))
                    if policy:
                        lines.insert(0, f"From our policy: {policy}")

                if lines:
                    return "\n\n".join(lines)

            # Step 2: customer only shared an ID (PAN, Aadhaar...) with no question
            if action == "retrieve" and partial.get("pii_masked"):
                return PII_ONLY_REPLY

            # Step 3: answer from the top retrieved policy document
            docs = partial.get("documents") or []
            if docs:
                text = " ".join(docs[0].page_content.split())
                return f"From our banking policies: {text[:600]}"

            # Step 4: nothing to answer from
            return TROUBLE_REPLY

        except Exception as e:
            # This runs when the LLM has already failed. Raising here would show
            # the customer an error, so log it and return a safe message.
            logger.error(f"Error in FallbackAnswer: {str(e)}")
            return TROUBLE_REPLY


def fallback_answer(partial: dict):
    return FallbackAnswer().build_answer(partial)
