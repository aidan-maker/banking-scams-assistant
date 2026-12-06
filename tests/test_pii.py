"""Masking personal details before a question leaves the machine (offline)."""

import pytest

from bank_assist.pii import luhn_ok, mask


@pytest.mark.parametrize(
    "text, expected, found",
    [
        ("My card 4111 1111 1111 1111 was charged", "My card [card number] was charged", ["card number"]),
        ("card 4111-1111-1111-1111", "card [card number]", ["card number"]),
        ("BSB 062-000 account 12345678", "BSB [BSB] account [account or ID number]", ["BSB", "account or ID number"]),
        ("They called from 0412 345 678", "They called from [phone number]", ["phone number"]),
        ("They called from +61 412 345 678", "They called from [phone number]", ["phone number"]),
        ("Email me at jo.smith+bank@example.com.au", "Email me at [email address]", ["email address"]),
        ("my TFN is 123 456 782", "my TFN is [account or ID number]", ["account or ID number"]),
    ],
)
def test_personal_details_are_masked(text, expected, found):
    m = mask(text)
    assert m.text == expected and m.found == found


@pytest.mark.parametrize(
    "text",
    [
        "Is 1800 595 160 really IDCARE?",  # service numbers name organisations
        "Lifeline is 13 11 14",
        "I complained on 2026-11-03 and again on 3/11/2026",  # dates are needed for deadlines
        "I lost $15,000 in 2025 to a scam",  # amounts and years
        "Within 30 calendar days, see RG 271.56",
    ],
)
def test_ordinary_numbers_are_left_alone(text):
    m = mask(text)
    assert m.text == text and not m.changed


def test_each_label_is_reported_once():
    assert mask("cards 4111 1111 1111 1111 and 5555 5555 5555 4444").found == ["card number"]


def test_luhn():
    assert luhn_ok("4111111111111111") and not luhn_ok("4111111111111112")
