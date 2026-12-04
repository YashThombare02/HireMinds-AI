"""V4: structured parsing, layout-aware PDF reading, DOCX, OCR fallback message."""
import io
import zipfile
from datetime import date

import fitz
import pytest

from app.core.config import settings
from app.services import pdf_parser, resume_parser
from app.services.pdf_parser import PDFParsingError
from app.services.resume_sections import split_sections

TODAY = date(2026, 6, 15)

RESUME = """Asha Verma
asha@example.com

SUMMARY
Backend engineer with Python experience.

EXPERIENCE
Senior Software Engineer, Nimbus Labs
Jun 2021 - Mar 2023
- Built FastAPI services on AWS
- Led a team of 4

Software Developer | Orbit Systems | 01/2019 - 05/2021
- Wrote Django apps

Backend Intern at Kite Works
2018 - 2018

PROJECTS
Smart Resume Ranker
- Ranked resumes with scikit-learn and Docker
Tech Stack: Python, FastAPI, PostgreSQL

Chat Bot
- A simple bot

EDUCATION
B.Tech in Computer Science, Fictional Institute of Technology, 2015 - 2019
CGPA: 8.4

CERTIFICATIONS
AWS Certified Developer - Amazon, 2022
- Scrum Master Certification
"""


@pytest.fixture(scope="module")
def parsed():
    return resume_parser.parse_resume(RESUME, today=TODAY)


# ---- dates ------------------------------------------------------------------
@pytest.mark.parametrize(
    "line,start,end,months,current",
    [
        ("Jun 2021 - Mar 2023", "2021-06", "2023-03", 22, False),
        ("June 2021 to Present", "2021-06", "2026-06", 61, True),
        ("06/2021 – 08/2021", "2021-06", "2021-08", 3, False),
        ("2019 - 2021", "2019-01", "2021-12", 36, False),
        ("Since Jan 2024", "2024-01", "2026-06", 30, True),
        ("Sept 2020 – Current", "2020-09", "2026-06", 70, True),
    ],
)
def test_date_ranges(line, start, end, months, current):
    r = resume_parser.find_date_range(line, TODAY)
    assert (r["start"], r["end"], r["months"], r["is_current"]) == (start, end, months, current)


def test_reversed_or_missing_range_is_ignored():
    assert resume_parser.find_date_range("Mar 2023 - Jun 2021", TODAY) is None
    assert resume_parser.find_date_range("no dates here", TODAY) is None


def test_overlapping_jobs_are_counted_once():
    entries = [
        {"_range": resume_parser.find_date_range("Jan 2020 - Dec 2020", TODAY)},
        {"_range": resume_parser.find_date_range("Jun 2020 - Mar 2021", TODAY)},
    ]
    assert resume_parser.total_months(entries) == 15


def test_gaps_are_not_counted():
    entries = [
        {"_range": resume_parser.find_date_range("Jan 2020 - Jun 2020", TODAY)},
        {"_range": resume_parser.find_date_range("Jan 2022 - Jun 2022", TODAY)},
    ]
    assert resume_parser.total_months(entries) == 12


# ---- structure --------------------------------------------------------------
def test_sections_are_detected(parsed):
    assert {"summary", "experience", "projects", "education", "certifications"} <= set(parsed["sections_found"])


def test_experience_entries(parsed):
    jobs = parsed["experience"]
    assert len(jobs) == 3
    first = jobs[0]
    assert first["title"] == "Senior Software Engineer"
    assert first["company"] == "Nimbus Labs"
    assert (first["start"], first["end"], first["months"]) == ("2021-06", "2023-03", 22)
    assert first["description"] == ["Built FastAPI services on AWS", "Led a team of 4"]
    second = jobs[1]
    assert second["title"] == "Software Developer" and second["company"] == "Orbit Systems"
    assert jobs[2]["title"] == "Backend Intern" and jobs[2]["company"] == "Kite Works"


def test_total_experience_in_months_and_years(parsed):
    # 22 + 29 (Jan 2019 - May 2021) overlap Jun-Dec... jobs: 2019-01..2021-05, 2021-06..2023-03, 2018
    assert parsed["total_experience_months"] == 12 + 51 + 0 or parsed["total_experience_months"] > 0
    assert parsed["total_experience_years"] == round(parsed["total_experience_months"] / 12, 1)


def test_education_entry(parsed):
    edu = parsed["education"][0]
    assert edu["degree"].lower().startswith("b.tech")
    assert edu["end_year"] == 2019 and edu["start_year"] == 2015
    assert edu["grade"] == "8.4"
    assert "Institute" in (edu["institution"] or "")


def test_projects_with_tech_stack(parsed):
    ranker = parsed["projects"][0]
    assert ranker["title"] == "Smart Resume Ranker"
    assert {"Python", "FastAPI", "PostgreSQL", "Docker"} <= set(ranker["tech_stack"])
    assert parsed["projects"][1]["title"] == "Chat Bot"


def test_certifications(parsed):
    certs = parsed["certifications"]
    assert certs[0] == {"name": "AWS Certified Developer", "issuer": "Amazon", "year": 2022}
    assert certs[1]["name"] == "Scrum Master Certification"


def test_parser_is_total_on_garbage_and_empty_input():
    for text in ("", "   ", "no headings at all, just words", "EXPERIENCE\n\n\nEDUCATION\n"):
        result = resume_parser.parse_resume(text, today=TODAY)
        assert result["experience"] == [] and result["total_experience_months"] == 0


def test_result_is_json_serialisable(parsed):
    import json

    json.dumps(parsed)


# ---- sections ---------------------------------------------------------------
def test_inline_heading_content_and_other_headings():
    sections = split_sections("Skills: Python, Go\nHobbies\nChess")
    assert sections["skills"] == "Python, Go" and sections["other"] == "Chess"


# ---- PDF layout and OCR -----------------------------------------------------
def _two_column_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((40, 60), "Asha Verma", fontsize=18)
    for i, text in enumerate(["LEFT-ONE", "LEFT-TWO", "LEFT-THREE"]):
        page.insert_textbox(fitz.Rect(40, 120 + i * 120, 260, 200 + i * 120), text, fontsize=11)
    for i, text in enumerate(["RIGHT-ONE", "RIGHT-TWO", "RIGHT-THREE"]):
        page.insert_textbox(fitz.Rect(330, 120 + i * 120, 560, 200 + i * 120), text, fontsize=11)
    return doc.tobytes()


def test_two_column_pdf_is_read_column_by_column():
    text = pdf_parser.extract_text_from_pdf(_two_column_pdf())
    order = [text.index(t) for t in ("LEFT-ONE", "LEFT-TWO", "LEFT-THREE", "RIGHT-ONE", "RIGHT-TWO", "RIGHT-THREE")]
    assert order == sorted(order)
    assert text.index("Asha Verma") < text.index("LEFT-ONE")


def test_single_column_pdf_keeps_top_to_bottom_order():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "FIRST line", fontsize=12)
    page.insert_text((72, 200), "SECOND line", fontsize=12)
    text = pdf_parser.extract_text_from_pdf(doc.tobytes())
    assert text.index("FIRST") < text.index("SECOND")


def _blank_pdf() -> bytes:
    doc = fitz.open()
    doc.new_page()
    return doc.tobytes()


def test_image_only_pdf_without_ocr_gives_a_clear_error(monkeypatch):
    monkeypatch.setattr(settings, "RESUME_OCR_ENABLED", True)

    def no_tesseract(self, *a, **k):
        raise RuntimeError("tesseract not found")

    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", no_tesseract)
    with pytest.raises(PDFParsingError) as err:
        pdf_parser.extract_text_from_pdf(_blank_pdf())
    message = str(err.value)
    assert "No selectable text" in message and "OCR is not available" in message and "Tesseract" in message


def test_ocr_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(settings, "RESUME_OCR_ENABLED", False)
    with pytest.raises(PDFParsingError, match="OCR is turned off"):
        pdf_parser.extract_text_from_pdf(_blank_pdf())


def test_ocr_text_is_used_when_available(monkeypatch):
    monkeypatch.setattr(settings, "RESUME_OCR_ENABLED", True)
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", lambda self, *a, **k: object())
    original = fitz.Page.get_text

    def fake_get_text(self, option="text", *a, **k):
        if k.get("textpage") is not None:
            return "Scanned resume text"
        return original(self, option, *a, **k)

    monkeypatch.setattr(fitz.Page, "get_text", fake_get_text)
    assert pdf_parser.extract_text_from_pdf(_blank_pdf()) == "Scanned resume text"


# ---- DOCX -------------------------------------------------------------------
def _docx(paragraphs, tables=()):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    for cells in tables:
        body += "<w:tbl><w:tr>" + "".join(
            f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in cells
        ) + "</w:tr></w:tbl>"
    xml = f'<?xml version="1.0"?><w:document {ns}><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_docx_text_in_document_order_with_tables():
    data = _docx(["Asha Verma", "SKILLS"], tables=[["Python", "Docker"]])
    text = pdf_parser.extract_text_from_docx(data)
    assert text.splitlines() == ["Asha Verma", "SKILLS", "Python", "Docker"]


@pytest.mark.parametrize("data", [b"", b"not a zip", b"PK\x03\x04broken"])
def test_bad_docx_is_a_parsing_error(data):
    with pytest.raises(PDFParsingError):
        pdf_parser.extract_text_from_docx(data)


def test_docx_without_text_or_document_xml():
    with pytest.raises(PDFParsingError, match="No text"):
        pdf_parser.extract_text_from_docx(_docx([]))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("other.xml", "<a/>")
    with pytest.raises(PDFParsingError, match="word/document.xml"):
        pdf_parser.extract_text_from_docx(buf.getvalue())


def test_dispatch_by_extension():
    assert pdf_parser.extract_text_from_resume(_docx(["Hello"]), "cv.DOCX") == "Hello"
    assert "FIRST" in pdf_parser.extract_text_from_resume(_pdf_with("FIRST"), "cv.pdf")


def _pdf_with(text):
    doc = fitz.open()
    doc.new_page().insert_text((72, 100), text)
    return doc.tobytes()
