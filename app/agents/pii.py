import re

from app.common.logger import get_logger
from app.common.custom_exception import CustomException

logger = get_logger(__name__)

# What gets masked (only regex, no LLM call):
#   card number (13-19 digits)   -> XXXX-XXXX-XXXX-4521   (last 4 kept, card tools need it)
#   Aadhaar (12 digits)          -> XXXX-XXXX-9012
#   mobile (+91 / 10 digits)     -> XXXXXX3210
#   bank account number          -> XXXXXX7890
#   PAN (ABCDE1234F)             -> [PAN]
#   email                        -> r***@gmail.com
#   OTP / PIN / CVV / password   -> otp [REDACTED]
# Demo IDs like ACC-1001, TXN-5001, CASE-3001 and "card ending 4521" are NOT touched.

# "otp 482913", "my pin is 1234", "cvv: 123" -> keyword + a value that has a digit.
# "reset my pin" has no value, so it is left as it is.
SECRET_PATTERN = re.compile(
    r"\b(otp|one[\s-]?time[\s-]?password|m?pin|cvv|cvc|password|passcode)\b"
    r"(\s*(?:is|was|:|=|-)\s*|\s+)"
    r"(?=\S*\d)[^\s,.;]{3,12}",
    re.IGNORECASE,
)

# 9 to 19 digits, spaces/dashes allowed, optional +91.
# Not after a letter or dash, so ACC-1001 / TXN-5001 never match.
DIGIT_RUN_PATTERN = re.compile(r"(?<![\w-])(\+91[\s-]?)?\d(?:[\s-]?\d){8,18}(?![\w-])")

PAN_PATTERN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)
EMAIL_PATTERN = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")

# Number after "account number" / "a/c" -> it is an account number, not a card.
ACCOUNT_BEFORE_PATTERN = re.compile(r"(account|a/c|acct)\s*(no\.?|number|num)?\s*[:#-]?\s*$", re.IGNORECASE)
# Number after "UTR" / "ref" -> it is a payment reference, not PII. Keep it.
REFERENCE_BEFORE_PATTERN = re.compile(r"(utr|ref(erence)?|txn)\s*(no\.?|number|id)?\s*[:#-]?\s*$", re.IGNORECASE)


# Names used in the safety note shown to the customer
PII_NAMES = {
    "card": "card number",
    "aadhaar": "Aadhaar number",
    "pan": "PAN",
    "phone": "mobile number",
    "account_number": "account number",
    "email": "email address",
}
SECRET_KINDS = ("otp", "onetimepassword", "pin", "mpin", "cvv", "cvc", "password", "passcode")


class PIIMasker:

    def safety_notice(self, found):
        """Fixed warning shown above the reply when the customer typed PII.
        Written in code, not by the LLM, so it is always there and always the same."""
        if not found:
            return ""

        has_secret = any(kind in SECRET_KINDS for kind in found)
        names = (["OTP / PIN"] if has_secret else []) + [PII_NAMES[k] for k in found if k in PII_NAMES]
        what = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

        it_is = "it is" if len(names) == 1 else "they are"
        note = f"I've hidden the {what} you typed, so {it_is} not stored or sent to our AI."
        if has_secret:
            note += (" NexaBank will never ask for your OTP, PIN or CVV. If you shared it with anyone, "
                     "block your card and change your PIN now.")
        else:
            note += " Please don't type full card, Aadhaar or PAN numbers in chat."

        return "**Security note:** " + note

    def mask_number(self, match, text, found):
        raw = match.group(0)
        text_before = text[: match.start()]

        if REFERENCE_BEFORE_PATTERN.search(text_before):
            return raw

        digits = re.sub(r"\D", "", raw)
        has_country_code = raw.startswith("+91")
        if has_country_code:
            digits = digits[2:]
        last4 = digits[-4:]

        if ACCOUNT_BEFORE_PATTERN.search(text_before):
            found.append("account_number")
            return f"XXXXXX{last4}"

        if not has_country_code and 13 <= len(digits) <= 19:
            found.append("card")
            return f"XXXX-XXXX-XXXX-{last4}"

        if not has_country_code and len(digits) == 12:
            found.append("aadhaar")
            return f"XXXX-XXXX-{last4}"

        if len(digits) == 10 and digits[0] in "6789":
            found.append("phone")
            return f"XXXXXX{last4}"

        found.append("account_number")
        return f"XXXXXX{last4}"

    def mask_pii(self, text: str):
        """Returns (masked_text, list of PII kinds found)."""
        try:
            if not text:
                return text, []

            found = []

            def mask_secret(m):
                found.append(m.group(1).lower().replace(" ", "").replace("-", ""))
                return f"{m.group(1)} [REDACTED]"

            def mask_pan(m):
                found.append("pan")
                return "[PAN]"

            def mask_email(m):
                found.append("email")
                return f"{m.group(1)}***@{m.group(2)}"

            text = SECRET_PATTERN.sub(mask_secret, text)
            text = DIGIT_RUN_PATTERN.sub(lambda m: self.mask_number(m, m.string, found), text)
            text = PAN_PATTERN.sub(mask_pan, text)
            text = EMAIL_PATTERN.sub(mask_email, text)

            found = list(dict.fromkeys(found))  # remove duplicates, keep order
            if found:
                logger.info(f"PIIMasker masked: {found}")
            return text, found

        except Exception as e:
            logger.error(f"Error in PIIMasker: {str(e)}")
            raise CustomException("PIIMasker Failed", e)


def mask_pii(text: str):
    return PIIMasker().mask_pii(text)


def safety_notice(found):
    return PIIMasker().safety_notice(found)
