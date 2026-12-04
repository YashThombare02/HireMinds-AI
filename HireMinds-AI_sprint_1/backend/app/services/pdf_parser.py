"""
PDF Parsing service powered by PyMuPDF (fitz)
Provides file validation, integrity checks, and text extraction.
"""
import io
import logging
import re
import zipfile
from xml.etree import ElementTree

import fitz  # PyMuPDF

from app.core.config import settings

logger = logging.getLogger(__name__)


class PDFParsingError(Exception):
    """Custom exception raised when PDF parsing or validation fails."""
    pass


def validate_pdf_content(file_bytes: bytes, max_size_mb: int = 10) -> None:
    """
    Validate PDF file integrity, size, and header signatures.
    Raises PDFParsingError if validation fails.
    """
    if not file_bytes:
        raise PDFParsingError("Uploaded file is empty.")

    max_size_bytes = max_size_mb * 1024 * 1024
    if len(file_bytes) > max_size_bytes:
        raise PDFParsingError(f"File size exceeds maximum allowed limit of {max_size_mb}MB.")

    # Check for PDF magic header (%PDF-)
    if not file_bytes.startswith(b"%PDF-"):
        raise PDFParsingError("Invalid file signature. File is not a valid PDF document.")


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """
    Extract readable text from a PDF document using PyMuPDF.
    Returns cleaned text string or raises PDFParsingError on failure.
    """
    validate_pdf_content(file_bytes)

    try:
        # Open PDF from in-memory byte stream
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise PDFParsingError(f"Failed to open PDF document: {str(exc)}") from exc

    try:
        if doc.is_encrypted:
            raise PDFParsingError("Password-protected or encrypted PDFs are not supported.")

        if doc.page_count == 0:
            raise PDFParsingError("PDF document has 0 pages.")

        extracted_pages = []
        for page_idx in range(doc.page_count):
            page = doc.load_page(page_idx)
            text = layout_aware_page_text(page)
            if text:
                extracted_pages.append(text.strip())

        full_text = "\n\n".join(extracted_pages).strip()

        if not full_text:
            full_text = _ocr_document(doc)

        # Normalize line endings and whitespace
        cleaned_text = "\n".join(line.rstrip() for line in full_text.splitlines() if line.strip())
        return cleaned_text

    finally:
        doc.close()


# --------------------------------------------------------------------------- #
# Layout-aware reading order                                                   #
# --------------------------------------------------------------------------- #
def layout_aware_page_text(page) -> str:
    """
    Text of one page in reading order.

    ``get_text("text")`` follows the order objects were written to the file, which
    interleaves the two columns of a typical resume template line by line. Here
    the text blocks are grouped: full-width blocks (headers) first, then the left
    column top to bottom, then the right column.
    """
    try:
        blocks = [b for b in page.get_text("blocks") if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()]
    except Exception:  # noqa: BLE001 - fall back to the plain extractor on any layout failure
        return page.get_text("text")
    if not blocks:
        return ""
    width = float(page.rect.width) or 1.0
    mid_left, mid_right = 0.55 * width, 0.45 * width
    left = [b for b in blocks if b[2] <= mid_left]
    right = [b for b in blocks if b[0] >= mid_right]
    spanning = [b for b in blocks if b not in left and b not in right]
    two_columns = len(left) >= 2 and len(right) >= 2 and len(spanning) <= max(2, len(blocks) // 4)
    if not two_columns:
        ordered = sorted(blocks, key=lambda b: (round(b[1], 0), b[0]))
    else:
        top_of_columns = min(min(b[1] for b in left), min(b[1] for b in right))
        header = sorted((b for b in spanning if b[1] <= top_of_columns + 1), key=lambda b: b[1])
        rest = [b for b in spanning if b not in header]
        ordered = (
            header
            + sorted(left, key=lambda b: b[1])
            + sorted(right, key=lambda b: b[1])
            + sorted(rest, key=lambda b: b[1])
        )
    return "\n".join(str(b[4]).strip() for b in ordered)


# --------------------------------------------------------------------------- #
# OCR fallback for scanned PDFs                                                #
# --------------------------------------------------------------------------- #
_NO_TEXT_MESSAGE = (
    "No selectable text found in the PDF. The document may be an image-only scan or empty."
)


def _ocr_document(doc) -> str:
    """
    OCR an image-only PDF. Needs Tesseract on the server; when it is missing the
    error says so, rather than pretending the file was empty.
    """
    if not settings.RESUME_OCR_ENABLED:
        raise PDFParsingError(_NO_TEXT_MESSAGE + " OCR is turned off on this server.")
    pages = []
    try:
        for page_idx in range(min(doc.page_count, settings.RESUME_OCR_MAX_PAGES)):
            page = doc.load_page(page_idx)
            textpage = page.get_textpage_ocr(language="eng", dpi=200, full=True)
            text = page.get_text("text", textpage=textpage)
            if text and text.strip():
                pages.append(text.strip())
    except Exception as exc:  # noqa: BLE001 - PyMuPDF raises a bare RuntimeError when Tesseract is absent
        logger.warning("OCR fallback unavailable: %s", exc)
        raise PDFParsingError(
            _NO_TEXT_MESSAGE
            + " OCR is not available on this server (install Tesseract OCR and set TESSDATA_PREFIX to enable"
            " scanned resumes). Upload a text-based PDF or a DOCX instead."
        ) from exc
    text = "\n\n".join(pages).strip()
    if not text:
        raise PDFParsingError(_NO_TEXT_MESSAGE + " OCR found no readable text either.")
    return text


# --------------------------------------------------------------------------- #
# DOCX                                                                         #
# --------------------------------------------------------------------------- #
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MAX_DOCX_XML_BYTES = 30 * 1024 * 1024


def validate_docx_content(file_bytes: bytes, max_size_mb: int = 10) -> None:
    if not file_bytes:
        raise PDFParsingError("Uploaded file is empty.")
    if len(file_bytes) > max_size_mb * 1024 * 1024:
        raise PDFParsingError(f"File size exceeds maximum allowed limit of {max_size_mb}MB.")
    if not file_bytes.startswith(b"PK"):
        raise PDFParsingError("Invalid file signature. File is not a valid DOCX document.")


def extract_text_from_docx(file_bytes: bytes) -> str:
    """Text of a .docx in document order, paragraphs and table cells included."""
    validate_docx_content(file_bytes)
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > _MAX_DOCX_XML_BYTES:
                raise PDFParsingError("The DOCX document is too large to process.")
            xml_bytes = archive.read("word/document.xml")
    except KeyError as exc:
        raise PDFParsingError("Invalid DOCX: word/document.xml is missing.") from exc
    except zipfile.BadZipFile as exc:
        raise PDFParsingError("Failed to open DOCX document: it is not a valid zip archive.") from exc
    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as exc:
        raise PDFParsingError(f"Failed to read DOCX content: {exc}") from exc

    lines = []
    for paragraph in root.iter(f"{_W}p"):
        parts = []
        for node in paragraph.iter():
            if node.tag == f"{_W}t" and node.text:
                parts.append(node.text)
            elif node.tag in (f"{_W}tab",):
                parts.append("\t")
            elif node.tag in (f"{_W}br", f"{_W}cr"):
                parts.append("\n")
        line = "".join(parts).strip()
        if line:
            lines.append(line)
    text = "\n".join(lines).strip()
    if not text:
        raise PDFParsingError("No text found in the DOCX document.")
    return re.sub(r"\n{3,}", "\n\n", text)


def extract_text_from_resume(file_bytes: bytes, filename: str) -> str:
    """Dispatch on the file name: .pdf or .docx."""
    name = (filename or "").lower()
    if name.endswith(".docx"):
        return extract_text_from_docx(file_bytes)
    return extract_text_from_pdf(file_bytes)
