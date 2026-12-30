import re

from app.agents.nodes.guard_node import CAPABILITY_PATTERN, SUPPORT_KEYWORD_PATTERN
from app.common.logger import get_logger
from app.common.custom_exception import CustomException

logger = get_logger(__name__)

# Backup classifier: used only when the LLM classifier fails
# (Groq "Failed to generate JSON", timeout, rate limit).
# It returns the same fields as UnifiedClassificationSchema, using keywords.
# No network call, so it never fails.

# (tool_name, category, keywords) -> first match wins.
# Specific intents (lost, block, failed) come before broad ones (card, transaction).
TOOL_RULES = [
    ("report_lost_stolen", "card", ("lost", "stolen", "chori", "kho gaya", "missing card")),
    ("block_card", "card", ("block", "freeze my card", "band karo", "band kar")),
    ("card_replacement", "card", ("replace", "replacement", "new card", "naya card")),
    ("card_status", "card", ("card status", "is my card", "card active", "card blocked", "status of my card",
                             "my card status", "card ending", "card details", "crd-")),
    ("missing_kyc_documents", "kyc", ("kyc document", "documents needed", "which documents", "missing document")),
    ("kyc_status", "kyc", ("kyc",)),
    ("failed_transaction", "transaction", ("fail", "declined", "debited but", "money deducted", "paisa kat", "not received")),
    # before "pending", which is also inside "spending"
    ("spending_summary", "account", ("spending", "spent", "expense")),
    ("pending_transaction", "transaction", ("pending",)),
    ("duplicate_transaction", "transaction", ("duplicate", "charged twice", "double", "twice")),
    ("create_dispute_case", "dispute", ("raise a dispute", "file a dispute", "open a dispute", "raise dispute")),
    ("transaction_status", "transaction", ("txn-", "utr", "transaction status", "status of transaction")),
    ("recent_transactions", "account", ("recent transaction", "last transaction", "mini statement", "statement",
                                        "bill payment", "bill paid", "bills", "salary", "transactions")),
    ("get_balance", "account", ("balance", "how much money", "kitna paisa", "kitne paise")),
    ("get_account_details", "account", ("account details", "my account", "branch", "ifsc", "card limit", "limit")),
    ("create_dispute_case", "dispute", ("raise a dispute", "file a dispute", "open a dispute", "complaint", "dispute")),
    ("check_case_status", "dispute", ("case-", "case status", "my case", "ticket status")),
]

ESCALATE_KEYWORDS = ("fraud", "scam", "hacked", "unauthori", "lawyer", "legal", "ombudsman", "police", "rbi complaint")
NEGATIVE_KEYWORDS = ("angry", "worst", "frustrat", "useless", "pathetic", "not happy", "disappointed")
URGENT_KEYWORDS = ("urgent", "immediately", "asap", "right now", "stolen", "fraud", "hacked")

GREETING_PATTERN = re.compile(
    r"^\s*(?:h+i+|he+y+|hel+o+|hlo+|hey there|hi there|namaste|namaskar|good (?:morning|afternoon|evening)"
    r"|thanks?|thank you|thx|ty|ok(?:ay)?|bye|how are (?:you|u))(?:\s+(?:nexa|bot|there|ji|bhai))?[!?.,\s]*$",
    re.IGNORECASE,
)
# "my ..." or an ID in the message -> customer is asking about their own data
PERSONAL_PATTERN = re.compile(r"\b(my|mera|meri|mere)\b|acc-|crd-|txn-|case-|user_|\d{4}")
# "what is the charge for ...", "how does ... work" -> policy question, use knowledge base
POLICY_QUESTION_PATTERN = re.compile(r"\b(what is|what are|how (do|does|long|much does)|policy|rules?|charges? for|fee for)\b")


class RuleClassifier:

    def find_second_tool(self, message, keywords, category):
        """One message can ask two things: "KYC pending on ACC-1007, and card limit?"
        Remove the first ask (keyword + next word, so "kyc pending" is not read as a
        pending transaction) and look for a tool from a DIFFERENT category."""
        rest = message
        for keyword in keywords:
            rest = re.sub(re.escape(keyword) + r"\s*\w*", " ", rest)

        for tool_name, other_category, other_keywords in TOOL_RULES:
            if other_category != category and any(k in rest for k in other_keywords):
                return tool_name
        return "none"

    def classify(self, ticket: str):
        try:
            message = (ticket or "").lower()

            result = {
                "urgency": "high" if any(k in message for k in URGENT_KEYWORDS) else "medium",
                "sentiment": "negative" if any(k in message for k in NEGATIVE_KEYWORDS) else "neutral",
            }

            # Step 1: fraud / legal -> hand over to a human
            if any(k in message for k in ESCALATE_KEYWORDS):
                result.update({"category": "fraud", "action": "escalate", "tool_name": "none", "urgency": "high"})
                logger.info("RuleClassifier: escalate")
                return result

            # Step 2: greeting or "what can you do" -> normal reply
            if GREETING_PATTERN.match(message) or CAPABILITY_PATTERN.search(message):
                result.update({"category": "general", "action": "respond", "tool_name": "none", "sentiment": "positive"})
                logger.info("RuleClassifier: greeting")
                return result

            # Step 3: banking keyword -> tool (or knowledge base for policy questions)
            for tool_name, category, keywords in TOOL_RULES:
                if not any(k in message for k in keywords):
                    continue

                is_personal = PERSONAL_PATTERN.search(message)
                is_policy_question = POLICY_QUESTION_PATTERN.search(message)
                is_action = tool_name in ("block_card", "report_lost_stolen", "create_dispute_case")

                if is_policy_question and not is_personal and not is_action:
                    result.update({"category": category, "action": "retrieve", "tool_name": "none"})
                else:
                    result.update({
                        "category": category,
                        "action": "call_tool",
                        "tool_name": tool_name,
                        "also_tool": self.find_second_tool(message, keywords, category),
                    })
                logger.info(f"RuleClassifier: {result['action']} {result['tool_name']}")
                return result

            # Step 4: banking words but no tool -> search the knowledge base
            if SUPPORT_KEYWORD_PATTERN.search(message):
                category = "charges" if any(k in message for k in ("charge", "fee", "penalty")) else "general"
                result.update({"category": category, "action": "retrieve", "tool_name": "none"})
                logger.info("RuleClassifier: retrieve (policy question)")
                return result

            # Step 5: nothing about banking -> politely decline
            result.update({"category": "general", "action": "out_of_scope", "tool_name": "none"})
            logger.info("RuleClassifier: out_of_scope")
            return result

        except Exception as e:
            logger.error(f"Error in RuleClassifier: {str(e)}")
            raise CustomException("RuleClassifier Failed", e)

def rule_classify(ticket: str):
    return RuleClassifier().classify(ticket)
