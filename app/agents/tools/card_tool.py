import json
from app.config.config import CARDS_PATH
from app.agents.tools.persist import SessionScoped, save_json

class CardTool:

    def __init__(self):
        with open(CARDS_PATH, "r") as f:
            self._cards = SessionScoped(json.load(f))

    @property
    def cards(self) -> dict:
        """This conversation's cards (writes never leak to other visitors)."""
        return self._cards.view()

    def save_cards(self):
        save_json(CARDS_PATH, self.cards)

    def find_by_last4(self, card_last4: str, account_id: str = None):
        """All cards ending in card_last4, narrowed to account_id when given."""
        card_last4 = str(card_last4).strip()
        matches = [(cid, c) for cid, c in self.cards.items() if c.get("last4") == card_last4]
        if account_id and len(matches) > 1:
            acc = str(account_id).strip().upper()
            on_account = [(cid, c) for cid, c in matches if c.get("account_id") == acc]
            if on_account:
                matches = on_account
        return matches

    def cards_for_account(self, account_id: str):
        account_id = str(account_id).strip().upper()
        results = []
        for card_id, card in self.cards.items():
            if card.get("account_id") == account_id:
                row = card.copy()
                row["card_id"] = card_id
                results.append(row)
        return results

    def find_card(self, card_id: str = None, card_last4: str = None, account_id: str = None):
        """Returns (card_id, card, clarification). Last-4 digits are not unique
        across customers, so an ambiguous match asks instead of guessing."""
        if card_id and str(card_id).strip():
            cid = str(card_id).strip().upper()
            if cid in self.cards:
                return cid, self.cards[cid], None
        if card_last4:
            matches = self.find_by_last4(card_last4, account_id)
            if len(matches) == 1:
                cid, card = matches[0]
                # Safety net: the card must belong to the account we are talking
                # about. Never block / replace another account's card by mistake.
                if account_id and card.get("account_id") != str(account_id).strip().upper():
                    return None, None, {
                        "success": False,
                        "needs_clarification": True,
                        "message": (
                            f"The card ending {card_last4} is not linked to {str(account_id).strip().upper()}. "
                            "Please confirm the account ID and card last 4 digits, so I act on the right card."
                        ),
                    }
                return cid, card, None
            if len(matches) > 1:
                return None, None, {
                    "success": False,
                    "needs_clarification": True,
                    "message": (
                        f"More than one card ends in {card_last4}. Please share the account ID "
                        "(e.g. ACC-1007) or the card ID (e.g. CRD-7007) so the right card is used."
                    ),
                }
            # Customer gave last 4 digits but no card ends with them:
            # say that, instead of asking for the last 4 digits again.
            return None, None, {
                "success": False,
                "needs_clarification": True,
                "message": (
                    f"I couldn't find a card ending in {card_last4}. Please check the last 4 digits, "
                    "or share the account ID (e.g. ACC-1007). Demo cards include 4521 on ACC-1007."
                ),
            }
        return None, None, None

    def card_status(self, card_id: str = None, card_last4: str = None, account_id: str = None):
        cid, card, clarify = self.find_card(card_id, card_last4, account_id)
        if clarify:
            return clarify
        if card is None:
            return {
                "success": False,
                "needs_clarification": True,
                "message": "Please share your card last 4 digits (e.g. 4521) or card ID (e.g. CRD-7001).",
            }
        card_copy = card.copy()
        card_copy["card_id"] = cid
        return {
            "success": True,
            "card": card_copy,
        }

    def block_card(self, card_id: str = None, card_last4: str = None, account_id: str = None):
        cid, card, clarify = self.find_card(card_id, card_last4, account_id)
        if clarify:
            return clarify
        if card is None:
            return {
                "success": False,
                "needs_clarification": True,
                "message": "Please share the card last 4 digits to block (e.g. 4521).",
            }
        card["status"] = "blocked"
        card["blocked_on"] = "2026-09-15"
        self.cards[cid] = card
        self.save_cards()
        return {
            "success": True,
            "mutation": True,
            "message": f"Card ending {card['last4']} has been blocked.",
            "card_id": cid,
            "status": "blocked",
        }

    def report_lost_stolen(self, card_id: str = None, card_last4: str = None, account_id: str = None):
        cid, card, clarify = self.find_card(card_id, card_last4, account_id)
        if clarify:
            return clarify
        if card is None:
            return {
                "success": False,
                "needs_clarification": True,
                "message": "Please share the card last 4 digits for lost/stolen reporting.",
            }
        card["status"] = "blocked"
        card["reported_lost_stolen"] = True
        card["blocked_on"] = "2026-09-15"
        self.cards[cid] = card
        self.save_cards()
        return {
            "success": True,
            "mutation": True,
            "message": f"Card ending {card['last4']} reported lost/stolen and blocked.",
            "card_id": cid,
            "case_reference": f"CASE-LS-{card['last4']}",
        }

    def card_replacement(self, card_id: str = None, card_last4: str = None, account_id: str = None):
        cid, card, clarify = self.find_card(card_id, card_last4, account_id)
        if clarify:
            return clarify
        if card is None:
            return {
                "success": False,
                "needs_clarification": True,
                "message": "Please share the card last 4 digits for replacement.",
            }
        card["replacement_status"] = "requested"
        card["replacement_requested_on"] = "2026-09-15"
        self.cards[cid] = card
        self.save_cards()
        return {
            "success": True,
            "mutation": True,
            "message": f"Replacement card requested for card ending {card['last4']}. Delivery in 5-7 business days.",
            "card_id": cid,
            "replacement_status": "requested",
        }
