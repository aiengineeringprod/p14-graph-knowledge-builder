"""Stage 2 - redact: remove personal data before any model call or storage.

Redaction runs before extraction, so a model never sees raw e-mail addresses, national IDs, phone numbers or
payment card numbers. Card candidates must also pass the Luhn checksum to avoid redacting ordinary numbers.
"""

import re
from dataclasses import dataclass

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_PHONE = re.compile(r"(?<!\w)\+?\d{1,3}[ .-]?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}\b")


@dataclass(frozen=True)
class Redaction:
    text: str
    kinds: list[str]


def luhn_valid(digits: str) -> bool:
    total, double = 0, False
    for char in reversed(digits):
        value = int(char)
        if double:
            value *= 2
            if value > 9:
                value -= 9
        total += value
        double = not double
    return total % 10 == 0


def redact(text: str) -> Redaction:
    kinds: list[str] = []

    def card(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        if 13 <= len(digits) <= 19 and luhn_valid(digits):
            if "CARD" not in kinds:
                kinds.append("CARD")
            return "[CARD]"
        return match.group(0)

    cleaned = text
    for kind, pattern, token in (
        ("EMAIL", _EMAIL, "[EMAIL]"),
        ("SSN", _SSN, "[SSN]"),
        ("PHONE", _PHONE, "[PHONE]"),
    ):
        if pattern.search(cleaned):
            kinds.append(kind)
            cleaned = pattern.sub(token, cleaned)
    cleaned = _CARD.sub(card, cleaned)
    return Redaction(text=cleaned, kinds=kinds)
