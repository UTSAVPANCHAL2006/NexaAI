"""Deterministic intent classifier used when the LLM classifier fails.

The LLM call can fail for reasons outside our control: the provider cannot
produce valid JSON ("Failed to generate JSON"), a timeout, or a rate limit.
A banking chat must still answer, so this keyword router returns the same
fields as UnifiedClassificationSchema. It is less flexible than the LLM but
never fails, and it costs no network call.
"""

from __future__ import annotations

import re
from typing import Any

# (tool_name, category, keywords) — first match wins, so specific intents
# (block, lost, failed) come before broad ones (card, transaction).
TOOL_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("report_lost_stolen", "card", ("lost", "stolen", "chori", "kho gaya", "missing card")),
    ("block_card", "card", ("block", "freeze my card", "band karo", "band kar")),
    ("card_replacement", "card", ("replace", "replacement", "new card", "naya card")),
    ("card_status", "card", ("card status", "is my card", "card active", "card blocked")),
    ("missing_kyc_documents", "kyc", ("kyc document", "documents needed", "which documents", "missing document")),
    ("kyc_status", "kyc", ("kyc",)),
    ("failed_transaction", "transaction", ("failed", "debited but", "money deducted", "paisa kat", "not received")),
    ("pending_transaction", "transaction", ("pending",)),
    ("duplicate_transaction", "transaction", ("duplicate", "charged twice", "double", "twice")),
    ("create_dispute_case", "dispute", ("raise a dispute", "file a dispute", "open a dispute", "raise dispute")),
    ("transaction_status", "transaction", ("txn-", "utr", "transaction status", "status of transaction")),
    ("recent_transactions", "account", ("recent transaction", "last transaction", "mini statement", "statement")),
    ("spending_summary", "account", ("spending", "spent", "expense")),
    ("get_balance", "account", ("balance", "how much money", "kitna paisa", "kitne paise")),
    ("get_account_details", "account", ("account details", "my account", "branch", "ifsc", "card limit", "limit")),
    ("create_dispute_case", "dispute", ("raise a dispute", "file a dispute", "open a dispute", "complaint", "dispute")),
    ("check_case_status", "dispute", ("case-", "case status", "my case", "ticket status")),
]

ESCALATE = ("fraud", "scam", "hacked", "unauthori", "lawyer", "legal", "ombudsman", "police", "rbi complaint")
GREETING = re.compile(r"^\s*(?:h+i+|he+y+|hel+o+|hlo+|hey there|hi there|namaste|namaskar|good (?:morning|afternoon|evening)|thanks?|thank you|thx|ty|ok(?:ay)?|bye|how are (?:you|u))(?:\s+(?:nexa|bot|there|ji|bhai))?[!?.,\s]*$", re.I)
NEGATIVE = ("angry", "worst", "frustrat", "useless", "pathetic", "not happy", "disappointed")
URGENT = ("urgent", "immediately", "asap", "right now", "stolen", "fraud", "hacked")


def rule_classify(ticket: str) -> dict[str, Any]:
    t = (ticket or "").lower()
    urgency = "high" if any(k in t for k in URGENT) else "medium"
    sentiment = "negative" if any(k in t for k in NEGATIVE) else "neutral"
    base = {"urgency": urgency, "sentiment": sentiment}

    if any(k in t for k in ESCALATE):
        return {**base, "category": "fraud", "action": "escalate", "tool_name": "none", "urgency": "high"}
    if GREETING.match(t):
        return {**base, "category": "general", "action": "respond", "tool_name": "none", "sentiment": "positive"}
    for tool, category, keywords in TOOL_RULES:
        if any(k in t for k in keywords):
            # Policy questions ("what is the charge for…", "how does … work")
            # want the knowledge base, not live account data.
            # "my …" / an ID in the message means the customer's own data.
            personal = re.search(r"\b(my|mera|meri|mere)\b|acc-|crd-|txn-|case-|\d{4}", t)
            if not personal and re.search(r"\b(what is|what are|how (do|does|long|much does)|policy|rules?|charges? for|fee for)\b", t) \
                    and tool not in ("block_card", "report_lost_stolen", "create_dispute_case"):
                return {**base, "category": category, "action": "retrieve", "tool_name": "none"}
            # A second, different live-data ask in the same message → also_tool.
            # Remove the first ask (its keyword and the word after it, so
            # "kyc pending" does not also read as a pending transaction).
            rest = t
            for k in keywords:
                rest = re.sub(re.escape(k) + r"\s*\w*", " ", rest)
            # Only a different domain counts ("lost card" must not also run block_card).
            also = next((t2 for t2, c2, kw in TOOL_RULES
                         if c2 != category and any(k in rest for k in kw)), "none")
            return {**base, "category": category, "action": "call_tool", "tool_name": tool, "also_tool": also}
    category = "charges" if any(k in t for k in ("charge", "fee", "penalty")) else "general"
    return {**base, "category": category, "action": "retrieve", "tool_name": "none"}
