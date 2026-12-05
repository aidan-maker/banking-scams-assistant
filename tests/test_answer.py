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

    def generate(self, system, prompt):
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


def test_uncited_answer_is_flagged():
    ans = answer("q", FakeStore([hit(1)]), FakeLLM({"answerable": True, "answer": "Yes, it is free."}), k=1)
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
    answer("How long?", store, llm, prompt="baseline")
    answer("How long?", store, llm, prompt="complete")
    assert [system for system, _ in llm.prompts] == [PROMPTS["baseline"], PROMPTS["complete"]]
    assert PROMPTS["baseline"] != PROMPTS["complete"]


def test_unreadable_reply_is_asked_again():
    class CutOff(FakeLLM):
        def generate(self, system, prompt):
            if not self.prompts:
                self.prompts.append((system, prompt))
                return LLMResult('{"answerable": true, "answer": "No, you do not need')
            return super().generate(system, prompt)

    ans = answer("q", FakeStore([hit(1)]), CutOff({"answerable": True, "answer": "No [1]."}), k=1)
    assert ans.answerable and ans.cited == [1]
