"""
Curated question bank (Lane L).

Hand-written MCQ and coding questions stored as JSON under
``app/data/question_bank/``. The bank is the fallback when no LLM is available
(step L2) and a quality baseline the generator can be compared against.

Entries use the same field names as the LLM generation payload, so they pass
through ``assessment_service.validate_generation_payload`` unchanged. Two extra
fields exist only in the bank and must never reach a candidate:
``id`` (stable reference) and, for coding questions, ``reference_solution``.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

BANK_DIR = Path(__file__).resolve().parents[1] / "data" / "question_bank"
CODING_FILE = "coding.json"

# Fields that exist only inside the bank and are stripped before use.
BANK_ONLY_FIELDS = ("id", "reference_solution")


class QuestionBankError(Exception):
    """The bank files are missing or malformed."""


@dataclass(frozen=True)
class QuestionBank:
    mcq: List[Dict[str, Any]] = field(default_factory=list)
    coding: List[Dict[str, Any]] = field(default_factory=list)

    def skills(self) -> List[str]:
        return sorted({q["skill_tag"] for q in self.mcq + self.coding})


def _read_json_list(path: Path) -> List[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise QuestionBankError(f"Cannot read {path.name}: {exc}") from exc
    if not isinstance(data, list):
        raise QuestionBankError(f"{path.name} must contain a JSON list.")
    return data


@lru_cache(maxsize=1)
def load_question_bank() -> QuestionBank:
    """Load every bank file. Cached; call ``load_question_bank.cache_clear()`` in tests."""
    if not BANK_DIR.is_dir():
        raise QuestionBankError(f"Question bank folder not found: {BANK_DIR}")

    mcq: List[Dict[str, Any]] = []
    coding: List[Dict[str, Any]] = []
    for path in sorted(BANK_DIR.glob("*.json")):
        items = _read_json_list(path)
        if path.name == CODING_FILE:
            coding.extend(items)
        else:
            mcq.extend(items)
    return QuestionBank(mcq=mcq, coding=coding)


def strip_bank_only_fields(question: Dict[str, Any]) -> Dict[str, Any]:
    """Copy of a bank question without ids or reference solutions."""
    return {k: v for k, v in question.items() if k not in BANK_ONLY_FIELDS}


# Skills any software role is reasonably asked about; used to top up a test when
# the job names too few bank skills, so a short test is never silently padded
# with questions about unrelated technologies.
FUNDAMENTALS = ("DSA", "OOP", "Git")

_ALIASES = {
    "js": "javascript", "nodejs": "javascript", "node": "javascript", "typescript": "javascript",
    "ts": "javascript", "reactjs": "react", "py": "python", "python3": "python",
    "postgres": "sql", "postgresql": "sql", "mysql": "sql", "sqlite": "sql",
    "algorithms": "dsa", "datastructures": "dsa", "oops": "oop", "objectoriented": "oop",
    "github": "git", "gitlab": "git", "containers": "docker", "dockercompose": "docker",
    "flask": "python", "django": "python",
}


def _norm(text: str) -> str:
    return "".join(ch for ch in str(text).lower() if ch.isalnum())


def _wanted_tags(job_skills: Sequence[str]) -> set:
    """Bank skill tags (normalised) that the job's skill list points at."""
    bank_tags = {_norm(tag) for tag in ("Python", "JavaScript", "SQL", "React", "FastAPI",
                                         "OOP", "DSA", "Git", "Docker")}
    wanted = set()
    for skill in job_skills:
        normalised = _norm(skill)
        if not normalised:
            continue
        if normalised in _ALIASES:
            wanted.add(_ALIASES[normalised])
        for tag in bank_tags:
            # "Python 3.11" -> python, "React Native" -> react
            if tag in normalised:
                wanted.add(tag)
    return wanted


def select_questions(
    job_skills: Sequence[str],
    mcq_count: int,
    coding_count: int,
    difficulty: Optional[str] = None,
    seed: int = 0,
) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Any]]:
    """
    Pick bank questions for a job, as a payload the generation validator accepts.

    Preference order: questions whose skill matches the job, then the general
    fundamentals (DSA, OOP, Git). Within a pool, the requested difficulty comes
    first. Choice is deterministic for a given ``seed`` (use the job id) so the
    same job gets the same test unless it is regenerated deliberately.

    Returns ``(payload, info)``; ``info`` says which skills matched and how many
    questions came from the fundamentals top-up.
    """
    bank = load_question_bank()
    wanted = _wanted_tags(job_skills)
    rng = random.Random(seed)

    def order(pool: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        pool = list(pool)
        rng.shuffle(pool)
        if difficulty in {"easy", "medium", "hard"}:
            pool.sort(key=lambda q: q["difficulty"] != difficulty)  # stable: keeps shuffle inside groups
        return pool

    def pick(items: List[Dict[str, Any]], count: int) -> Tuple[List[Dict[str, Any]], int]:
        matched = order([q for q in items if _norm(q["skill_tag"]) in wanted])
        filler = order([q for q in items
                        if _norm(q["skill_tag"]) not in wanted and q["skill_tag"] in FUNDAMENTALS])
        chosen = (matched + filler)[:count]
        topped_up = sum(1 for q in chosen if _norm(q["skill_tag"]) not in wanted)
        return chosen, topped_up

    mcq, mcq_filler = pick(bank.mcq, max(0, mcq_count))
    coding, coding_filler = pick(bank.coding, max(0, coding_count))
    payload = {
        "mcq_questions": [strip_bank_only_fields(q) for q in mcq],
        "coding_questions": [strip_bank_only_fields(q) for q in coding],
    }
    info = {
        "matched_skills": sorted(wanted),
        "fundamentals_top_up": mcq_filler + coding_filler,
        "question_ids": [q["id"] for q in mcq + coding],
    }
    return payload, info


def _same(actual: Any, expected: Any) -> bool:
    # Compare through JSON so tuples equal lists, exactly as the sandbox does.
    return json.loads(json.dumps(actual)) == json.loads(json.dumps(expected))


def check_reference_solution(question: Dict[str, Any]) -> List[str]:
    """
    Run a coding question's reference solution against its own test cases.

    Returns a list of problems (empty when every case passes). This executes
    code that lives in this repository, never anything a candidate submitted.
    """
    problems: List[str] = []
    namespace: Dict[str, Any] = {}
    try:
        exec(compile(question["reference_solution"], question["id"], "exec"), namespace)  # noqa: S102
        function = namespace[question["function_name"]]
    except Exception as exc:  # noqa: BLE001 - report any defect in the bank entry
        return [f"{question.get('id')}: reference solution does not load: {exc}"]

    for index, case in enumerate(question["test_cases"]):
        try:
            actual = function(*json.loads(json.dumps(case["input"])))
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{question['id']} case {index}: raised {type(exc).__name__}: {exc}")
            continue
        if not _same(actual, case["expected"]):
            problems.append(
                f"{question['id']} case {index}: expected {case['expected']!r}, got {actual!r}"
            )
    return problems


def validate_question_bank(bank: QuestionBank) -> List[str]:
    """Structural and behavioural problems across the whole bank (empty = healthy)."""
    # Imported here to avoid a circular import at module load time.
    from app.services import assessment_service

    problems: List[str] = []
    seen_ids = set()
    seen_prompts = set()

    for kind, items in (("mcq", bank.mcq), ("coding", bank.coding)):
        for item in items:
            qid = item.get("id")
            if not qid:
                problems.append(f"{kind}: a question has no id")
                continue
            if qid in seen_ids:
                problems.append(f"{qid}: duplicate id")
            seen_ids.add(qid)
            prompt = (item.get("prompt") or "").strip().lower()
            if prompt in seen_prompts:
                problems.append(f"{qid}: duplicate prompt")
            seen_prompts.add(prompt)
            if not item.get("skill_tag"):
                problems.append(f"{qid}: missing skill_tag")
            if item.get("difficulty") not in {"easy", "medium", "hard"}:
                problems.append(f"{qid}: difficulty must be easy, medium or hard")
            if not (item.get("explanation") or "").strip():
                problems.append(f"{qid}: missing explanation")

            payload = {
                "mcq_questions": [strip_bank_only_fields(item)] if kind == "mcq" else [],
                "coding_questions": [strip_bank_only_fields(item)] if kind == "coding" else [],
            }
            try:
                assessment_service.validate_generation_payload(
                    payload,
                    mcq_count=1 if kind == "mcq" else 0,
                    coding_count=1 if kind == "coding" else 0,
                )
            except assessment_service.AssessmentGenerationError as exc:
                problems.append(f"{qid}: fails generator validation: {exc}")

            if kind == "mcq":
                keys = [option.get("key") for option in item.get("options", [])]
                if item.get("correct_answer") not in keys:
                    problems.append(f"{qid}: correct_answer is not one of the option keys")
                texts = [option.get("text", "").strip().lower() for option in item.get("options", [])]
                if len(set(texts)) != len(texts):
                    problems.append(f"{qid}: duplicate option text")
            else:
                if not item.get("reference_solution"):
                    problems.append(f"{qid}: missing reference_solution")
                else:
                    problems.extend(check_reference_solution(item))
                if not any(case.get("hidden") for case in item.get("test_cases", [])):
                    problems.append(f"{qid}: needs at least one hidden test case")
    return problems
