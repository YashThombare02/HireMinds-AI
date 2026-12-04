"""Regression tests for the legacy section extractors that feed ATS scoring."""
from datetime import date

import pytest

from app.services import section_extractor as se

RESUME = """Rahul Sharma
Summary
Motivated engineer who will be a great fit.
Experience
Software Engineer, Acme Corp  Jan 2020 - Dec 2023
- Built APIs. Python (2 years), SQL (3 years)
Education
B.Tech in Computer Science, XYZ Institute of Technology 2016-2020 CGPA 8.2
Projects
Chat App | React, Node
Built a realtime chat
Used websockets for delivery
Tech Stack: React, Node
Portfolio Site
Designed a static site with Next.js
"""


def test_english_words_are_not_degrees():
    degrees = [r["degree"] for r in se.extract_education(RESUME)]
    assert degrees == ["B.Tech"]


@pytest.mark.parametrize("line", ["B.E. in Mechanical, 2019", "BE Computer Engineering", "M.S. in Data Science 2021",
                                  "MSc Physics", "MCA, 2020", "MBA Finance", "PhD in Chemistry", "B.Sc. Maths"])
def test_real_abbreviations_still_match(line):
    assert se.extract_education("Education\n" + line)


@pytest.mark.parametrize("line", ["Proficient in MS Office and MS Excel", "it will be fine", "bs detector"])
def test_prose_and_tools_are_not_degrees(line):
    assert se.extract_education("Education\nSome University\n" + line) == [
        {"degree": "Higher Education", "institution_context": "Some University", "year": None, "grade_or_cgpa": None}
    ]


def test_graduation_year_ignores_the_next_section():
    record = se.extract_education(RESUME)[0]
    assert record["year"] == "2020"
    assert record["grade_or_cgpa"] == "8.2"


def test_grade_needs_a_label_or_scale():
    text = "Education\nB.Tech Computer Science, Some College, 3 months internship"
    assert se.extract_education(text)[0]["grade_or_cgpa"] is None
    assert se.extract_education("Education\nB.Tech, Some College 8.7/10")[0]["grade_or_cgpa"] == "8.7"


def test_skill_tag_years_are_not_total_experience():
    exp = se.extract_experience("Skills\nPython (2 years)\n")
    assert exp["estimated_years"] is None


def test_years_come_from_dated_history():
    exp = se.extract_experience(RESUME)
    assert exp["estimated_years"] == 4.0  # Jan 2020 - Dec 2023


def test_explicit_claim_wins_when_larger():
    exp = se.extract_experience("Summary\n8+ years of experience in backend\nExperience\nDev\nAcme  2022 - 2023\n")
    assert exp["estimated_years"] == 8.0


def test_roles_are_deduplicated_and_taken_from_experience():
    exp = se.extract_experience(RESUME)
    assert exp["identified_roles"] == ["Software Engineer"]


def test_unbulleted_description_lines_stay_in_one_project():
    projects = se.extract_projects(RESUME)
    assert [p["title"] for p in projects] == ["Chat App | React, Node", "Portfolio Site"]
    assert "websockets" in projects[0]["description"] and "Tech Stack" in projects[0]["description"]


def test_no_projects_section_gives_no_projects():
    assert se.extract_projects("Skills\nPython\n") == []
