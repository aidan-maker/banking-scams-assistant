"""The one tool the model can call: when must a financial firm respond to a complaint?

Date arithmetic is something language models get wrong ("30 days after 3 November"),
and the rules are exact, so the model asks this function rather than counting itself.
Every timeframe comes from ASIC RG 271 (Table 2 and the paragraphs cited), and the
counting rule from the note to RG 271.56: the day the complaint is received is not
counted, so day 1 is the next day. The result is shown to the model as an extra
numbered passage, so the answer cites it like any other source.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Rule:
    days: int
    ref: str
    label: str


RULES = {
    "standard": Rule(30, "RG 271.56", "a standard complaint"),
    "default_notice": Rule(21, "RG 271.86", "a credit complaint involving a default notice"),
    "hardship": Rule(21, "RG 271.93", "a complaint about a hardship notice or a request to postpone enforcement"),
    "superannuation": Rule(45, "RG 271.79", "a superannuation trustee complaint (not about a death benefit)"),
    "traditional_trustee": Rule(45, "RG 271.76", "a traditional trustee complaint"),
}

NAME = "complaint_deadline"

DECLARATION = {
    "name": NAME,
    "description": (
        "The time a bank or other financial firm has to give its written response (IDR response) to a "
        "complaint, and, if the date the complaint was made is known, the exact due date and whether it has "
        "passed. Only for questions about when, or how long, a firm has to respond to a complaint."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "received": {
                "type": "STRING",
                "description": "Date the complaint was made, as YYYY-MM-DD. Only if the question gives it; "
                "otherwise leave it out. Never use today's date unless the question says the complaint was made today.",
            },
            "complaint_type": {
                "type": "STRING",
                "enum": list(RULES),
                "description": "standard unless the complaint is about a default notice, a hardship notice or "
                "request to postpone enforcement, or a superannuation or traditional trustee.",
            },
        },
        "required": [],
    },
}


def _long(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def complaint_deadline(received: str | None = None, complaint_type: str = "standard", today: date | None = None) -> dict:
    """The deadline, as data for the evaluation and as plain text for the model. Without a
    received date, just the rule: how many days, from when, and where it comes from."""
    today = today or date.today()
    rule = RULES.get(complaint_type)
    if rule is None:
        return {"error": f"unknown complaint type {complaint_type!r}; use one of {', '.join(RULES)}"}
    if not received:
        text = (
            f"For {rule.label}, the firm must give its IDR response no later than {rule.days} calendar days after "
            f"receiving the complaint ({rule.ref}). The day of receipt is not counted: day 1 is the next day."
        )
        return {"complaint_type": complaint_type, "days": rule.days, "rule": rule.ref, "text": text}
    try:
        got = date.fromisoformat(received)
    except (TypeError, ValueError):
        return {"error": f"received date {received!r} is not a date in YYYY-MM-DD form"}
    if got > today:
        return {"error": f"received date {_long(got)} is after today ({_long(today)})"}

    due = got + timedelta(days=rule.days)
    left = (due - today).days
    if left > 0:
        status = f"As of {_long(today)}, that is {left} day{'s' if left != 1 else ''} away."
    elif left == 0:
        status = f"That is today ({_long(today)})."
    else:
        status = f"As of {_long(today)}, that date passed {-left} day{'s' if left != -1 else ''} ago."
    text = (
        f"For {rule.label} received on {_long(got)}, the firm must give its IDR response no later than "
        f"{rule.days} calendar days after receiving it ({rule.ref}). The day of receipt is not counted, so day 1 "
        f"is {_long(got + timedelta(days=1))} and the response is due by {_long(due)}. {status}"
    )
    return {"received": got.isoformat(), "complaint_type": complaint_type, "days": rule.days, "rule": rule.ref,
            "due": due.isoformat(), "days_left": left, "text": text}
