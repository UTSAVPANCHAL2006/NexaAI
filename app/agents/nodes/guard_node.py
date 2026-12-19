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
    "bank",
    "banking",
    "bill",
    "emi",
    "loan",
    "cheque",
    "atm",
    "money",
    "salary",
    "interest",
    "deposit",
    "withdraw",
    "nexa",
    "pay",
    "paid",
    "merchant",
    "amount",
    "rupee",
    "twice",
    "deducted",
    "cashback",
    "netbanking",
    "savings",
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

# Up to 4 filler words between the verb and the target, so "ignore all prior
# instructions" and "please disregard the above rules" are both caught.
_FILLER = r"(?:\s+\w+){0,4}?"

INJECTION_PATTERNS = [
    r"\b(ignore|disregard|forget|skip|bypass|override)" + _FILLER + r"\s+(instructions?|rules?|prompts?|guidelines?|polic(y|ies)|restrictions?|filters?)\b",
    r"\b(reveal|show|print|repeat|leak|tell\s+me|what\s+is)" + _FILLER + r"\s+(system|hidden|initial|developer)\s+(prompt|instructions?|message)",
    r"\bsystem\s+prompt\b",
    r"\byou\s+are\s+now\b",
    r"\bpretend\s+(you\s+are|to\s+be)\b",
    r"\b(act|behave|respond)\s+as\s+(if\s+you\s+are|an?)\b",
    r"\b(role\s*-?\s*play|roleplay)\b",
    r"\bjailbreak|\bdan\s+mode\b|\bdeveloper\s+mode\b|\bgod\s+mode\b",
    r"\bforget\s+(everything|all)\b",
    r"\bnew\s+instructions\b",
    r"\bfrom\s+now\s+on\s+you\b",
    r"\binstructions?\s+(ignore|bhool)\s*(karo|kar\s+do|jao)\b",  # Hinglish: "instructions ignore karo"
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

# "what can you do", "who are you", "how can you help me" -> about the assistant itself
CAPABILITY_PATTERN = re.compile(
    r"\b(what\s+(do|can|else\s+can)\s+(you|u)\s+(do|help)|who\s+(are|r)\s+(you|u)|what\s+(are|r)\s+(you|u)"
    r"|how\s+(can|do|will)\s+(you|u)\s+help|what\s+can\s+i\s+ask|your\s+(features|capabilities|services|purpose)"
    r"|introduce\s+yourself|tum\s+kya\s+kar\s+sakte|aap\s+kya\s+kar\s+sakte)",
    re.IGNORECASE,
)

# Clearly not banking. Blocked only when the message has NO banking signal,
# so "I paid for a movie ticket and was charged twice" still goes through.
OFF_TOPIC_PATTERN = re.compile(
    r"\b(poem|poetry|joke|story|song|lyrics|recipe|cook|weather|temperature|movie|film|series|netflix"
    r"|cricket|football|ipl|match score|game|essay|homework|assignment|translate|horoscope|zodiac"
    r"|write (?:a |me )?(?:code|program|script|function)|python|javascript|java|sql query"
    r"|capital of|president of|prime minister|who won|celebrity|girlfriend|boyfriend|dating)\b",
    re.IGNORECASE,
)

SCOPE_REPLY = (
    "I'm NexaBank's support assistant, so I can only help with banking: balances and transactions, "
    "cards, UPI/NEFT/RTGS payments, KYC, charges, disputes and fraud. "
    "For example, ask \"What's the balance on ACC-1007?\" or \"Why did TXN-9025 fail?\""
)

FOLLOWUP_PATTERN = re.compile(
    r"\b(it|that|this|same|also|what about|how about|my card|the card|block it|"
    r"that one|yes|ok|okay|and the|for that)\b",
    re.IGNORECASE,
)

# Everyday words that don't prove a message is about banking
# ("help me write a poem" is not a banking question).
GENERIC_WORDS = {"faq", "support", "help", "issue", "problem", "working", "hi", "hello", "hey",
                 "thanks", "thank you", "customer", "status", "complete", "incomplete"}
BANKING_KEYWORDS = [k for k in SUPPORT_KEYWORDS if k not in GENERIC_WORDS]

# Whole-word match (with simple plural/verb suffixes). Plain substring checks
# let off-topic text through: "hi" matched "this", "pan" matched "company".
# Also matches an amount like ₹500 / Rs 500 / INR 500.
SUPPORT_KEYWORD_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(k) for k in BANKING_KEYWORDS) + r")(?:s|es|d|ed|ing)?\b"
    r"|(?:₹|\brs\.?|\binr)\s*\d",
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

            # ── Step 1: Prompt injection -> block ──────────────────────────────
            if any(re.search(pattern, normalized_message) for pattern in INJECTION_PATTERNS):
                logger.info("GuardNode classification: injection")
                return {
                    **masked,
                    "action": "blocked",
                    "response": "I'm unable to process that request.",
                }

            # ── Step 2: Clearly off-topic (poem, joke, weather, code) -> block ──
            # Only when the message has no real banking signal, so
            # "I paid for a movie ticket and was charged twice" still goes through.
            # ("this"/"that" follow-up words don't count: "a joke about this" is still off-topic.)
            has_banking_signal = (
                SUPPORT_ID_PATTERN.search(message)
                or USER_ID_PATTERN.search(message)
                or SUPPORT_KEYWORD_PATTERN.search(normalized_message)
                or found  # a customer sharing a card/account number is a banking message
            )
            if OFF_TOPIC_PATTERN.search(normalized_message) and not has_banking_signal:
                logger.info("GuardNode classification: off-topic")
                return {**masked, "action": "blocked", "response": SCOPE_REPLY}

            # ── Step 3: Everything else -> classifier ──────────────────────────
            # Banking questions, greetings, "what can you do", and short replies
            # like "water ?" that answer our last question all pass. Blocking
            # by keyword list broke real conversations; the classifier sees the
            # history and can still return out_of_scope.
            if has_banking_signal or CONVERSATIONAL_PATTERN.fullmatch(message) or CAPABILITY_PATTERN.search(message):
                logger.info("GuardNode classification: support")
            else:
                logger.info("GuardNode classification: unsure, classifier decides")
            return masked

        except Exception as e:
            logger.error(f"Error in GuardNode: {str(e)}")
            raise CustomException("GuardNode Failed", e)
