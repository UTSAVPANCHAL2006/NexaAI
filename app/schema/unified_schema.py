from typing import Literal, Optional
from pydantic import BaseModel, Field

# Every tool the ToolNode can run. A Literal makes the LLM pick one of these
# (structured output enforces it), so it can never invent "get_card_limits".
ToolName = Literal[
    "get_balance", "get_account_details", "recent_transactions", "spending_summary",
    "card_status", "block_card", "report_lost_stolen", "card_replacement",
    "transaction_lookup", "transaction_status", "failed_transaction", "pending_transaction", "duplicate_transaction",
    "kyc_status", "missing_kyc_documents", "kyc_verification_status",
    "check_case_status", "get_case", "create_dispute_case",
    "get_user", "none",
]


class UnifiedClassificationSchema(BaseModel):
    category: str = Field(description="Support category: account, card, transaction, kyc, dispute, charges, fraud, general")
    urgency: str = Field(description="Priority: low, medium, high")
    sentiment: str = Field(description="Customer sentiment: positive, neutral, negative")
    action: Literal["retrieve", "call_tool", "clarify", "escalate", "respond", "out_of_scope"] = Field(description="One of: retrieve, call_tool, clarify, escalate, respond, out_of_scope")
    tool_name: ToolName = Field(description="The tool to run for call_tool; none otherwise")
    also_tool: ToolName = Field(default="none", description="A second tool when ONE message asks for two kinds of live data (e.g. KYC status AND card limits); none otherwise")

    multi_step: bool = Field(default=False, description="True when the message asks for several things, or one ask needs the result of another")

    # Entity extraction
    case_id: Optional[str] = Field(default=None, description="Case ID (CASE-XXXX) if present, otherwise null")
    account_id: Optional[str] = Field(default=None, description="Account ID (ACC-XXXX) or Card ID (CRD-XXXX) if present, otherwise null")
    user_id: Optional[str] = Field(default=None, description="Customer ID (user_X) if present, otherwise null")
    card_last4: Optional[str] = Field(default=None, description="Card last 4 digits (e.g. 4521) if present, otherwise null")
    txn_id: Optional[str] = Field(default=None, description="Transaction ID (TXN-XXXX) or UTR if present, otherwise null")
