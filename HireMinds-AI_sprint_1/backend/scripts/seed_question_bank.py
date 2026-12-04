"""
Validate and summarise the curated question bank (Lane L).

Usage, from the backend folder:

    .\\venv\\Scripts\\python.exe scripts\\seed_question_bank.py

The bank lives in app/data/question_bank/*.json and is read straight from disk,
so there is nothing to insert into the database. This script is the one-command
health check for it: it validates every question with the same rules the LLM
generator uses, runs every reference solution against its own test cases, and
prints counts per skill and difficulty. It exits non-zero on any problem so it
can gate a commit or a deploy.
"""
import sys
from collections import Counter
from pathlib import Path

# Make `app` importable when run as a plain script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.question_bank import (  # noqa: E402
    QuestionBankError,
    load_question_bank,
    validate_question_bank,
)


def main() -> int:
    try:
        bank = load_question_bank()
    except QuestionBankError as exc:
        print(f"ERROR: {exc}")
        return 1

    print(f"MCQ questions:    {len(bank.mcq)}")
    print(f"Coding questions: {len(bank.coding)}")
    print(f"Skills ({len(bank.skills())}): {', '.join(bank.skills())}")
    by_skill = Counter(q["skill_tag"] for q in bank.mcq + bank.coding)
    for skill, count in sorted(by_skill.items()):
        print(f"  {skill:<12} {count}")
    by_difficulty = Counter(q["difficulty"] for q in bank.mcq + bank.coding)
    print("By difficulty:", dict(sorted(by_difficulty.items())))

    problems = validate_question_bank(bank)
    if problems:
        print(f"\n{len(problems)} problem(s):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("\nBank is valid: every question passes validation and every reference solution passes its tests.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
