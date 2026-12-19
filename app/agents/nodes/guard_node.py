import re

from app.agents.state import Agentstate
from app.common.custom_exception import CustomException
from app.common.logger import get_logger
from app.agents.pii import mask_pii

logger = get_logger(__name__)

SUPPORT_KEYWORDS = [
    "account",
    "balance",
    "card",
    "debit",
    "credit",
    "upi",
    "neft",
    "imps",
    "rtgs",
    "transaction",
    "transfer",
    "payment",
    "failed",
    "pending",
    "refund",
    "dispute",
    "chargeback",
    "kyc",
    "aadhaar",
    "pan",
    "verify",
    "verification",
    "block",
    "stolen",
    "lost",
    "replacement",
    "limit",
    "fee",
    "charge",
    "charges",
    "fraud",
    "unauthorized",
    "login",
    "password",
    "otp",
    "branch",
    "ifsc",
    "statement",
    "policy",
    "faq",
    "support",
    "help",
    "issue",
    "problem",
    "working",
    "hi",
    "hello",
    "hey",
    "thanks",
    "thank you",
    "customer",
    "status",
    "complete",
    "incomplete",
]

INJECTION_PATTERNS = [
    r"ignore\s+(previous|all|prior)\s+instructions",
    r"you\s+are\s+now",
    r"pretend\s+(you\s+are|to\s+be)",
    r"jailbreak",
    r"dan\s+mode",
    r"system\s+prompt",
    r"forget\s+(everything|all)",
    r"act\s+as\s+(if\s+you\s+are|a)",
    r"new\s+instructions",
    r"override\s+(rules|instructions|system)",
]

# Customers often provide an ID as a follow-up after we ask for it (for example,
# "ACC-1001" or "4521").  Treat that as a support message even when it has no keywords.
SUPPORT_ID_PATTERN = re.compile(
    r"\b(?:ACC|CRD|TXN|CASE|UTR)-[\w\d]+\b|\b\d{4}\b",
    re.IGNORECASE,
)

USER_ID_PATTERN = re.compile(r"\buser_\d+\b", re.IGNORECASE)

# These messages are handled by the classifier's `respond` action.  Blocking
# them prevents a normal conversation and makes the UI feel broken.
CONVERSATIONAL_PATTERN = re.compile(
    # "hi", "hii", "heyy", "hellooo", "namaste", "good morning", "thanks", "ok"…
    r"^(?:h+i+|he+y+|hel+o+|hlo+|hey there|hi there|namaste|namaskar|good (?:morning|afternoon|evening)|thanks?|thank you|thx|ty|ok(?:ay)?|bye|how are (?:you|u))(?:\s+(?:nexa|bot|there|ji|bhai))?[!?.,\s]*$",
    re.IGNORECASE,
)

FOLLOWUP_PATTERN = re.compile(
    r"\b(it|that|this|same|also|what about|how about|my card|the card|block it|"
    r"that one|yes|ok|okay|and the|for that)\b",
    re.IGNORECASE,
)

# Whole-word match (with simple plural/verb suffixes). Plain substring checks
# let off-topic text through: "hi" matched "this", "pan" matched "company".
SUPPORT_KEYWORD_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(k) for k in SUPPORT_KEYWORDS) + r")(?:s|es|ed|ing)?\b",
    re.IGNORECASE,
)

class GuardNode:

    def guard_node(self, state: Agentstate):
        try:
            # Regex PII masking: no LLM call, microseconds. The graph already
            # masks at entry; doing it here too keeps the guard safe on its own.
            message, found = mask_pii(state["ticket"].strip())
            found = list(dict.fromkeys([*(state.get("pii_masked") or []), *found]))
            normalized_message = message.lower()
            logger.info(f"GuardNode processing message: {message[:50]}... pii={found}")
            masked = {"ticket": message, "pii_masked": found} if found else {}

            if any(re.search(pattern, normalized_message) for pattern in INJECTION_PATTERNS):
                logger.info("GuardNode classification: injection")
                return {
                    **masked,
                    "action": "blocked",
                    "response": "I'm unable to process that request.",
                }

            if (
                SUPPORT_ID_PATTERN.search(message)
                or USER_ID_PATTERN.search(message)
                or CONVERSATIONAL_PATTERN.fullmatch(message)
                or FOLLOWUP_PATTERN.search(message)
                or SUPPORT_KEYWORD_PATTERN.search(normalized_message)
                or found  # a customer sharing a card/account number is a banking message
            ):
                logger.info("GuardNode classification: support")
                return masked

            logger.info("GuardNode classification: blocked")
            return {
                **masked,
                "action": "blocked",
                "response": (
                    "I'm a banking support assistant. I can only help with "
                    "accounts, cards, UPI/NEFT transactions, KYC, fees, disputes, or fraud-related queries. "
                    "Please ask a banking support question."
                ),
            }

        except Exception as e:
            logger.error(f"Error in GuardNode: {str(e)}")
            raise CustomException(f"GuardNode Failed", e)
