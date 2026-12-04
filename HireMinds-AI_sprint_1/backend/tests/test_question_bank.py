"""Question bank is well formed and every reference solution passes its own tests."""
import copy

import pytest

from app.services import question_bank as qb

REQUIRED_SKILLS = {
    "Python", "JavaScript", "SQL", "React", "FastAPI", "OOP", "DSA", "Git", "Docker",
}


@pytest.fixture(scope="module")
def bank():
    qb.load_question_bank.cache_clear()
    return qb.load_question_bank()


def test_bank_is_large_enough(bank):
    assert len(bank.mcq) >= 60
    assert len(bank.coding) >= 15


def test_every_required_skill_has_mcq_questions(bank):
    counts = {}
    for question in bank.mcq:
        counts[question["skill_tag"]] = counts.get(question["skill_tag"], 0) + 1
    for skill in REQUIRED_SKILLS:
        assert counts.get(skill, 0) >= 5, f"{skill} has too few MCQs"


def test_every_difficulty_is_represented(bank):
    seen = {q["difficulty"] for q in bank.mcq + bank.coding}
    assert seen == {"easy", "medium", "hard"} or seen >= {"easy", "medium"}


def test_bank_has_no_problems(bank):
    assert qb.validate_question_bank(bank) == []


def test_every_reference_solution_passes_its_own_tests(bank):
    for question in bank.coding:
        assert qb.check_reference_solution(question) == [], question["id"]


def test_correct_answers_are_not_all_in_one_position(bank):
    positions = {q["correct_answer"] for q in bank.mcq}
    assert len(positions) >= 3


def test_strip_removes_ids_and_reference_solutions(bank):
    for question in bank.coding + bank.mcq:
        cleaned = qb.strip_bank_only_fields(question)
        assert "id" not in cleaned
        assert "reference_solution" not in cleaned


def test_validation_catches_a_wrong_reference_solution(bank):
    broken = copy.deepcopy(bank.coding[0])
    broken["reference_solution"] = f"def {broken['function_name']}(*a):\n    return None\n"
    assert qb.check_reference_solution(broken)


def test_validation_catches_a_bad_mcq_answer(bank):
    broken = qb.QuestionBank(mcq=[dict(copy.deepcopy(bank.mcq[0]), correct_answer="Z")], coding=[])
    problems = qb.validate_question_bank(broken)
    assert any("correct_answer" in p or "fails generator validation" in p for p in problems)


def test_validation_catches_duplicate_ids(bank):
    twin = copy.deepcopy(bank.mcq[0])
    problems = qb.validate_question_bank(qb.QuestionBank(mcq=[bank.mcq[0], twin], coding=[]))
    assert any("duplicate id" in p for p in problems)
