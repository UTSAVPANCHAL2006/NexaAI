import json
from app.config.config import TRANSACTIONS_PATH

# Channel-specific guidance, aligned with support-agent-data/knowledge_base policies.
FAILED_GUIDANCE = {
    "UPI": "Failed UPI attempts should not debit the account; if debited, it is usually auto-reversed within 24-48 hours. Wait 30 minutes before retrying to avoid a duplicate debit.",
    "IMPS": "A failed IMPS should not debit the account; if it was debited and returned, it is credited back within 1-3 business days.",
    "NEFT": "A failed NEFT should not debit the account; if it was debited and returned, it is credited back within 1-3 business days.",
}
PENDING_GUIDANCE = {
    "UPI": "A pending UPI status can last up to 48 hours during network congestion; raise a request with the UTR if it stays pending beyond that.",
    "NEFT": "NEFT settles in batches; pending items may take up to 2 hours during peak hours, or the next working session outside banking hours.",
    "IMPS": "IMPS is usually instant; a pending IMPS normally resolves within a few hours.",
}


class TransactionTool:

    def __init__(self):
        with open(TRANSACTIONS_PATH, "r") as f:
            self.transactions = json.load(f)

    def by_txn_id(self, txn_id: str):
        txn_id = txn_id.strip().upper()
        txn = self.transactions.get(txn_id)
        if txn is None:
            return None, None
        row = txn.copy()
        row["txn_id"] = txn_id
        return txn_id, row

    def by_utr(self, utr: str):
        utr = utr.strip().upper()
        for txn_id, txn in self.transactions.items():
            if str(txn.get("utr", "")).upper() == utr:
                row = txn.copy()
                row["txn_id"] = txn_id
                return txn_id, row
        return None, None

    def transaction_lookup(self, txn_id: str = None, utr: str = None):
        if txn_id:
            found_id, row = self.by_txn_id(txn_id)
            if row:
                return {"success": True, "transaction": row}
        if utr:
            found_id, row = self.by_utr(utr)
            if row:
                return {"success": True, "transaction": row}
        return {
            "success": False,
            "needs_clarification": True,
            "message": "Please share transaction ID (e.g. TXN-9001) or UTR reference.",
        }

    def transaction_status(self, txn_id: str = None, utr: str = None):
        result = self.transaction_lookup(txn_id=txn_id, utr=utr)
        if not result.get("success"):
            return result
        txn = result["transaction"]
        return {
            "success": True,
            "txn_id": txn.get("txn_id"),
            "status": txn.get("status"),
            "channel": txn.get("channel"),
            "amount": txn.get("amount"),
            "currency": txn.get("currency"),
        }

    def failed_transaction(self, txn_id: str = None, utr: str = None):
        result = self.transaction_lookup(txn_id=txn_id, utr=utr)
        if not result.get("success"):
            return result
        txn = result["transaction"]
        if txn.get("status") != "failed":
            return {
                "success": True,
                "message": "This transaction is not in failed status.",
                "transaction": txn,
            }
        return {
            "success": True,
            "transaction": txn,
            "failure_reason": txn.get("failure_reason", "Unknown"),
            "analysis": FAILED_GUIDANCE.get(
                str(txn.get("channel", "")).upper(),
                "If the amount was debited for a failed transaction, it is reversed automatically; raise a dispute if it is not.",
            ),
        }

    def pending_transaction(self, txn_id: str = None, utr: str = None):
        result = self.transaction_lookup(txn_id=txn_id, utr=utr)
        if not result.get("success"):
            return result
        txn = result["transaction"]
        if txn.get("status") != "pending":
            return {
                "success": True,
                "message": "This transaction is not pending.",
                "transaction": txn,
            }
        return {
            "success": True,
            "transaction": txn,
            "note": PENDING_GUIDANCE.get(
                str(txn.get("channel", "")).upper(),
                "Pending items normally settle within one working day.",
            ),
        }

    def duplicate_transaction(self, txn_id: str = None, utr: str = None):
        result = self.transaction_lookup(txn_id=txn_id, utr=utr)
        if not result.get("success"):
            return result
        txn = result["transaction"]
        amount = txn.get("amount")
        account_id = txn.get("account_id")
        duplicates = []
        for other_id, other in self.transactions.items():
            if other_id == txn.get("txn_id"):
                continue
            if other.get("account_id") == account_id and other.get("amount") == amount:
                if other.get("status") == "success":
                    dup = other.copy()
                    dup["txn_id"] = other_id
                    duplicates.append(dup)
        return {
            "success": True,
            "reference_transaction": txn,
            "possible_duplicates": duplicates,
            "duplicate_detected": len(duplicates) > 0,
        }
