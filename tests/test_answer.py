"""Answering with a fake model: prompt layout, citation checks and refusals (offline)."""

import json

import pytest

from bank_assist.answer import REFUSAL, LLMResult, answer, build_prompt, parse_reply
from bank_assist.store import Hit


def hit(n: int) -> Hit:
    return Hit(f"c{n}", 0.8, f"Passage text {n}.", f"Doc {n}", f"https://x/{n}", None, n, n)


class FakeStore:
    def __init__(self, hits):
        self.hits = hits
        self.k = None

    def search(self, query, k=5):
        self.k = k
        return self.hits[:k]


class FakeLLM:
    name = "fake"

    def __init__(self, reply: dict | str):
        self.reply = reply if isinstance(reply, str) else json.dumps(reply)
        self.prompts: list[tuple[str, str]] = []

    def generate(self, system, prompt, schema=None, tools=None):
        self.prompts.append((system, prompt))
        return LLMResult(self.reply, input_tokens=100, output_tokens=20)


def test_prompt_numbers_passages_with_their_citations():
    prompt = build_prompt("How long?", [hit(1), hit(2)])
    assert "[1] Doc 1, p. 1\nPassage text 1." in prompt
    assert "[2] Doc 2, p. 2\nPassage text 2." in prompt
    assert prompt.index("</passages>") < prompt.index("Question: How long?")


def test_answer_keeps_valid_citations_in_order_of_use():
    store = FakeStore([hit(i) for i in range(1, 6)])
    llm = FakeLLM({"answerable": True, "answer": "Within 30 days [3]. You can then go to AFCA [1][3]."})
    ans = answer("How long?", store, llm, k=5)

    assert ans.answerable and ans.cited == [3, 1]
    assert [h.chunk_id for _, h in ans.sources] == ["c3", "c1"]
    assert ans.text == "Within 30 days [3]. You can then go to AFCA [1][3]."
    assert (ans.input_tokens, ans.output_tokens, ans.model) == (100, 20, "fake")
    assert len(llm.prompts) == 1 and store.k == 5


def test_citations_to_missing_passages_are_removed():
    answerable, text, cited, invalid = parse_reply(
        json.dumps({"answerable": True, "answer": "Call your bank [2][7]. Report it [9]."}), n_passages=5
    )
    assert cited == [2] and invalid == [7, 9]
    assert text == "Call your bank [2]. Report it."


def test_refusal_uses_fixed_wording():
    for reply in ({"answerable": False, "answer": ""}, {"answerable": False, "answer": "Sorry, no."}, {"answerable": True, "answer": " "}):
        answerable, text, cited, _ = parse_reply(json.dumps(reply), 5)
        assert (answerable, text, cited) == (False, REFUSAL, [])


def test_uncited_answer_is_flagged_without_guardrails():
    llm = FakeLLM({"answerable": True, "answer": "Yes, it is free."})
    ans = answer("q", FakeStore([hit(1)]), llm, k=1, guardrails=False, tools=False)
    assert ans.answerable and ans.uncited


def test_malformed_reply_raises_clear_error():
    with pytest.raises(ValueError, match="not the expected JSON"):
        parse_reply("Sure! The answer is 30 days.", 5)


def test_json_replies_may_be_fenced():
    from bank_assist.answer import load_json_reply

    assert load_json_reply('{"a": 1}') == {"a": 1}
    assert load_json_reply(' {"a": 1}\n```') == {"a": 1}  # Gemma's stray closing fence
    assert load_json_reply('```json\n{"a": 1}\n```') == {"a": 1}


def test_prompt_is_chosen_by_name():
    from bank_assist.answer import PROMPTS

    llm, store = FakeLLM({"answerable": False, "answer": ""}), FakeStore([hit(1)])
    answer("How long?", store, llm, prompt="baseline", tools=False)
    answer("How long?", store, llm, prompt="complete", tools=False)
    assert [system for system, _ in llm.prompts] == [PROMPTS["baseline"], PROMPTS["complete"]]
    assert PROMPTS["baseline"] != PROMPTS["complete"]


def test_unreadable_reply_is_asked_again():
    class CutOff(FakeLLM):
        def generate(self, system, prompt, schema=None, tools=None):
            if not self.prompts:
                self.prompts.append((system, prompt))
                return LLMResult('{"answerable": true, "answer": "No, you do not need')
            return super().generate(system, prompt, schema, tools)

    ans = answer("q", FakeStore([hit(1)]), CutOff({"answerable": True, "answer": "No [1]."}), k=1)
    assert ans.answerable and ans.cited == [1]


# --- Milestone 6: guardrails and the deadline tool ---------------------------


class Scripted(FakeLLM):
    """Replies in turn from a list; records each call's prompt, schema and tools."""

    def __init__(self, *replies):
        super().__init__("{}")
        self.replies = [r if isinstance(r, LLMResult) else LLMResult(json.dumps(r), 100, 20) for r in replies]
        self.calls = []

    def generate(self, system, prompt, schema=None, tools=None):
        self.calls.append({"prompt": prompt, "schema": schema, "tools": tools})
        return self.replies.pop(0)


def ok(text, on_question=True):
    return {"answerable": True, "answer": text, "answers_the_question": on_question}


def test_personal_details_never_reach_the_model_or_the_retriever():
    store, llm = FakeStore([hit(1)]), Scripted(ok("Call your bank [1]."))
    seen = []
    store.search = lambda q, k=5: seen.append(q) or [hit(1)]
    ans = answer("Someone used my card 4111 1111 1111 1111, what now?", store, llm, k=1, tools=False)
    assert "4111" not in seen[0] and "4111" not in llm.calls[0]["prompt"]
    assert "[card number]" in llm.calls[0]["prompt"] and ans.masked == ["card number"]


def test_far_off_question_is_refused_without_a_model_call():
    far = Hit("c1", 0.40, "Unrelated.", "Doc", "u", None, 1, 1)
    llm = Scripted()
    ans = answer("Who won the footy?", FakeStore([far]), llm, k=1, tools=False)
    assert not ans.answerable and ans.guard.startswith("off topic") and llm.calls == []


def test_answer_that_misses_the_question_is_refused():
    llm = Scripted(ok("Change your passwords [1].", on_question=False))
    ans = answer("How do I reset my app password?", FakeStore([hit(1)]), llm, k=1, tools=False)
    assert not ans.answerable and "self-check" in ans.guard
    assert "answers_the_question" in llm.calls[0]["schema"]["properties"]


def test_uncited_answer_is_asked_again_then_refused():
    llm = Scripted(ok("It is free."), ok("It is free [1]."))
    ans = answer("q", FakeStore([hit(1)]), llm, k=1, tools=False)
    assert ans.answerable and ans.cited == [1] and "no citations" in llm.calls[1]["prompt"]

    llm = Scripted(ok("It is free."), ok("Still free."))
    ans = answer("q", FakeStore([hit(1)]), llm, k=1, tools=False)
    assert not ans.answerable and ans.guard == "no citations" and ans.llm_calls == 2


def test_model_can_call_the_deadline_tool_and_cite_its_result():
    from datetime import date

    call = LLMResult("", 120, 5, tool_calls=[{"name": "complaint_deadline", "args": {"received": "2026-11-03"}}])
    llm = Scripted(call, ok("Your bank had to respond by 3 December 2026 [2]."))
    ans = answer("I complained on 3 November. When must they reply?", FakeStore([hit(1)]), llm, k=1,
                 today=date(2026, 12, 6))
    assert llm.calls[0]["tools"][0]["name"] == "complaint_deadline" and llm.calls[1]["tools"] is None
    assert "Today's date: 2026-12-06" in llm.calls[0]["prompt"]
    assert "due by 3 December 2026" in llm.calls[1]["prompt"]  # the tool's result, shown as passage [2]
    assert ans.answerable and ans.cited == [2] and ans.sources[0][1].citation() == "Complaint deadline calculator, RG 271.56"
    assert ans.tool_calls[0]["result"]["due"] == "2026-12-03"
    assert (ans.llm_calls, ans.input_tokens) == (2, 220)


def test_guardrails_off_is_the_milestone_5_pipeline():
    llm = Scripted({"answerable": True, "answer": "Free [1]."})
    answer("card 4111 1111 1111 1111", FakeStore([Hit("c1", 0.40, "x", "Doc", "u", None, 1, 1)]), llm, k=1,
           guardrails=False, tools=False)
    assert llm.calls[0]["schema"] is None and llm.calls[0]["tools"] is None
    assert "4111 1111 1111 1111" in llm.calls[0]["prompt"] and "Today's date" not in llm.calls[0]["prompt"]


@pytest.mark.parametrize("question, has_date", [
    ("I complained on 3 November.", True), ("I complained on Nov 3", True), ("on 2026-10-20", True),
    ("I complained today", True), ("two weeks ago", True), ("last Friday", True), ("in March", True),
    ("How long does my bank have to respond?", False), ("You may complain about this complaint", False),
    ("What if they miss the last deadline?", False),
])
def test_date_words(question, has_date):
    from bank_assist.answer import DATE_WORDS

    assert bool(DATE_WORDS.search(question)) == has_date


def test_tool_date_the_question_never_gave_is_dropped():
    from datetime import date

    call = LLMResult("", 10, 1, tool_calls=[{"name": "complaint_deadline", "args": {"received": "2026-12-06"}}])
    llm = Scripted(call, ok("Within 30 calendar days [2]."))
    ans = answer("How long does my bank have to respond to a complaint?", FakeStore([hit(1)]), llm, k=1,
                 today=date(2026, 12, 6))
    tc = ans.tool_calls[0]
    assert tc["args"] == {"dropped_received": "2026-12-06"} and "due" not in tc["result"]
    assert "no later than 30 calendar days" in llm.calls[1]["prompt"] and "due by" not in llm.calls[1]["prompt"]
