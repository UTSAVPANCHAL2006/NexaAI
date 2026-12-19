"""Regex PII masking, run before any LLM call, log line, trace or memory write.

No model is involved, so it takes microseconds and behaves the same every
time. What is masked:

  card number (13-19 digits)  → XXXX-XXXX-XXXX-4521   (last 4 kept: tools need it)
  Aadhaar (12 digits)         → XXXX-XXXX-9012
  mobile (+91, 10 digits)     → XXXXXX3210
  bank account (9-18 digits)  → XXXXXX7890
  PAN (ABCDE1234F)            → [PAN]
  email                       → r***@gmail.com
  OTP / PIN / CVV / password  → otp [REDACTED]        (the value is never needed)

Demo IDs such as ACC-1001, CRD-7007, TXN-5001 and CASE-… are not PII and are
left alone, as are 4-digit card endings ("card ending 4521").
"""

from __future__ import annotations

import re

# A secret keyword followed by a value that contains a digit ("otp 482913",
# "my pin is 1234", "cvv: 123"). "reset my pin" has no value, so it stays.
SECRET = re.compile(
    r"\b(otp|one[\s-]?time[\s-]?password|m?pin|cvv|cvc|password|passcode)\b"
    r"(\s*(?:is|was|:|=|-)\s*|\s+)"
    r"(?=\S*\d)[^\s,.;]{3,12}",
    re.IGNORECASE,
)

# Runs of 9-19 digits, optionally grouped by spaces or dashes, optionally +91.
# Not preceded by a letter or dash, so ACC-1001 / TXN-5001 / UTR123… never match.
DIGIT_RUN = re.compile(r"(?<![\w-])(\+91[\s-]?)?\d(?:[\s-]?\d){8,18}(?![\w-])")

PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)
EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")

# "account number 1234…" / "a/c 1234…": a long number there is an account, not a card.
ACCOUNT_BEFORE = re.compile(r"(account|a/c|acct)\s*(no\.?|number|num)?\s*[:#-]?\s*$", re.IGNORECASE)
# A long number right after "UTR" or "ref" is a payment reference, not PII.
REFERENCE_BEFORE = re.compile(r"(utr|ref(erence)?|txn)\s*(no\.?|number|id)?\s*[:#-]?\s*$", re.IGNORECASE)


def _mask_digits(match: re.Match, text: str, found: list[str]) -> str:
    raw = match.group(0)
    if REFERENCE_BEFORE.search(text[: match.start()]):
        return raw
    digits = re.sub(r"\D", "", raw)
    has_cc = raw.startswith("+91")
    if has_cc:
        digits = digits[2:]
    last4 = digits[-4:]

    if ACCOUNT_BEFORE.search(text[: match.start()]):
        found.append("account_number")
        return f"XXXXXX{last4}"
    if not has_cc and 13 <= len(digits) <= 19:
        found.append("card")
        return f"XXXX-XXXX-XXXX-{last4}"
    if not has_cc and len(digits) == 12:
        found.append("aadhaar")
        return f"XXXX-XXXX-{last4}"
    if len(digits) == 10 and digits[0] in "6789":
        found.append("phone")
        return f"XXXXXX{last4}"
    found.append("account_number")
    return f"XXXXXX{last4}"


def mask_pii(text: str) -> tuple[str, list[str]]:
    """Returns the masked text and the kinds of PII that were found."""
    if not text:
        return text, []
    found: list[str] = []

    def secret(m: re.Match) -> str:
        found.append(m.group(1).lower().replace(" ", "").replace("-", ""))
        return f"{m.group(1)} [REDACTED]"

    text = SECRET.sub(secret, text)
    text = DIGIT_RUN.sub(lambda m: _mask_digits(m, m.string, found), text)

    def pan(m: re.Match) -> str:
        found.append("pan")
        return "[PAN]"

    text = PAN.sub(pan, text)

    def email(m: re.Match) -> str:
        found.append("email")
        return f"{m.group(1)}***@{m.group(2)}"

    text = EMAIL.sub(email, text)
    return text, list(dict.fromkeys(found))
