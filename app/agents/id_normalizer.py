import re

from app.common.logger import get_logger
from app.common.custom_exception import CustomException

logger = get_logger(__name__)

# Customers type IDs in many ways. Rewrite them to one format before the
# guard, classifier and tools see the message:
#   "acc- 1012", "acc 1012", "acc1012", "account 1012", "a/c no 1012" -> ACC-1012
#   "txn 9012", "txn9012", "transaction id 9012"                      -> TXN-9012
#   ("transaction 2499" is left alone: it may be an amount)
#   "case 3001", "case no. 3001"                                      -> CASE-3001
#   "crd 7007", "card id 7007"                                        -> CRD-7007
# Only 4-digit numbers are rewritten (demo IDs are 4 digits). Real 9-18 digit
# account numbers were already masked by PIIMasker, so they never match here.
# "card 4521" / "card ending 4521" is a card's last 4 digits and is NOT touched.

ID_RULES = [
    ("ACC", re.compile(r"\b(?:acc(?:ount)?|a/c)\.?\s*(?:no\.?|number|id|#)?\s*[-:#]?\s*(\d{4})(?!\d)", re.IGNORECASE)),
    # "transaction 2499" may be an amount, so "transaction" needs "id"/"no" after it
    ("TXN", re.compile(r"\b(?:txn\s*(?:no\.?|number|id|#)?|transaction\s*(?:no\.?|number|id|#))\s*[-:#]?\s*(\d{4})(?!\d)", re.IGNORECASE)),
    ("CASE", re.compile(r"\bcase\s*(?:no\.?|number|id|#)?\s*[-:#]?\s*(\d{4})(?!\d)", re.IGNORECASE)),
    ("CRD", re.compile(r"\b(?:crd|card\s*id)\s*[-:#]?\s*(\d{4})(?!\d)", re.IGNORECASE)),
]


class IdNormalizer:

    def normalize(self, text: str):
        try:
            if not text:
                return text

            new_text = text
            for prefix, pattern in ID_RULES:
                new_text = pattern.sub(lambda m: f"{prefix}-{m.group(1)}", new_text)

            if new_text != text:
                logger.info(f"IdNormalizer: {text[:60]!r} -> {new_text[:60]!r}")
            return new_text

        except Exception as e:
            logger.error(f"Error in IdNormalizer: {str(e)}")
            raise CustomException("IdNormalizer Failed", e)


def normalize_ids(text: str):
    return IdNormalizer().normalize(text)
