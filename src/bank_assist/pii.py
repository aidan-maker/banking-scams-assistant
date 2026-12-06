"""Mask personal details in a question before it leaves the machine.

The free Gemini tier may use requests to improve Google's products, and nothing in the
guidance needs a reader's card or account number to answer. So numbers that identify a
person or an account, and email addresses, are replaced with a label before retrieval and
before the model sees the question. Names and street addresses are not detected: they
can't be told apart from ordinary words reliably with patterns, and the limit is stated
to the user (README) rather than hidden.

Service numbers stay: 1800 / 1300 / 13 numbers are how people name organisations
("Is 1800 595 160 really IDCARE?"), and they identify no one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

SERVICE_NUMBER = re.compile(r"\b(?:1[38]00[ -]?\d{3}[ -]?\d{3}|13[ -]?\d{2}[ -]?\d{2})\b")
DATE = re.compile(r"\b(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})\b")  # kept: deadlines need them
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
# Digit groups joined by single spaces or hyphens, e.g. "4111 1111 1111 1111" or "062-000 12345678".
DIGIT_RUN = re.compile(r"(?<![\d/.])\+?\d(?:[ -]?\d)*(?![\d/.])")
PHONE = re.compile(r"^(?:\+?61|0)[2-478]\d{8}$")  # digits only, after removing spaces


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def _label(run: str) -> str | None:
    """What a run of digits is, or None to leave it (short numbers, amounts, years)."""
    digits = re.sub(r"\D", "", run)
    if 13 <= len(digits) <= 19 and luhn_ok(digits):
        return "card number"
    if PHONE.match(digits):
        return "phone number"
    if re.fullmatch(r"\d{3}[ -]\d{3}", run):
        return "BSB"
    if len(digits) >= 6:  # account numbers, tax file numbers, customer numbers
        return "account or ID number"
    return None


@dataclass
class Masked:
    text: str
    found: list[str] = field(default_factory=list)  # labels of what was removed, in order, no repeats

    @property
    def changed(self) -> bool:
        return bool(self.found)


def mask(text: str) -> Masked:
    found: list[str] = []
    keep: dict[str, str] = {}

    def protect(m: re.Match) -> str:  # hide service numbers and dates from the digit rules
        key = f"\x00{len(keep)}\x00"
        keep[key] = m.group(0)
        return key

    def note(label: str) -> str:
        if label not in found:
            found.append(label)
        return f"[{label}]"

    out = DATE.sub(protect, SERVICE_NUMBER.sub(protect, text))
    out = EMAIL.sub(lambda m: note("email address"), out)
    out = DIGIT_RUN.sub(lambda m: note(label) if (label := _label(m.group(0))) else m.group(0), out)
    for key, original in keep.items():
        out = out.replace(key, original)
    return Masked(out, found)
