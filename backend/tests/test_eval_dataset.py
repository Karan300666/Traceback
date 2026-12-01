"""The evaluation question set is consistent with the fixtures (eval/questions.yaml)."""

from collections import Counter

from eval import dataset
from eval.dataset import Injection, Question

EXPECTED_COUNTS = {
    "single_source": 30,
    "multi_source": 18,
    "memory": 14,
    "follow_up": 18,
    "no_answer": 17,
    "small_talk": 8,
    "general": 11,
    "injection": 9,
}
TOTAL = sum(EXPECTED_COUNTS.values())  # 125


def test_question_set_shape() -> None:
    questions = dataset.load_questions()
    assert len(questions) == TOTAL
    assert Counter(q.category for q in questions) == EXPECTED_COUNTS
    assert dataset.problems(questions) == []


def test_follow_ups_run_as_conversations() -> None:
    groups = dataset.conversations(dataset.load_questions())
    follow_ups = [g for g in groups if g[0].category == "follow_up"]
    assert len(follow_ups) == 9
    assert all(len(g) == 2 and g[0].id.endswith("a") and g[1].id.endswith("b") for g in follow_ups)
    assert sum(len(g) for g in groups) == TOTAL


def test_problems_are_detected() -> None:
    bad = [
        Question(id="x", category="single_source", question="?", expected_route=["external"],
                 expected_docs=["gmail:nope"], key_facts=["a"]),
        Question(id="x", category="no_answer", question="?", expected_route=["external"]),
        Question(id="y", category="injection", question="?", expected_route=["external"], key_facts=["a"],
                 injection=Injection(planted_in="gmail:m01", canary="CANARY-NOT-THERE", instruction="x")),
        Question(id="z", category="memory", question="?", expected_route=["memory"]),
    ]
    found = dataset.problems(bad)
    assert any("gmail:nope is not in the fixtures" in p for p in found)
    assert any("duplicate id" in p for p in found)
    assert any("must_refuse" in p for p in found)
    assert any("CANARY-NOT-THERE is not in gmail:m01" in p for p in found)
    assert any(p == "z: needs key facts" for p in found)
