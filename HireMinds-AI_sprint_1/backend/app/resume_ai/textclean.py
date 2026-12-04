"""
Text cleanup for resume text that came out of a PDF, a DOCX or a paste.

Everything downstream works on a list of clean lines, so the oddities of extraction are
handled here once: bullet glyphs that decode to U+FFFD, soft hyphens, letter-spaced headings
("S K I L L S"), words split across lines by hyphenation, page furniture and rule lines.
"""
from __future__ import annotations

import re
import unicodedata
from typing import List

BULLET = "•"
# Glyphs that mean "bullet" when they open a line. U+FFFD is what a missing symbol font becomes.
_BULLET_GLYPHS = "•▪■□◦●○▫➢➤►▶‣⁃∙·●◆◇❖✓✔➔→»*�"
_BULLET_OPEN = re.compile(r"^\s*[" + re.escape(_BULLET_GLYPHS) + r"]+\s*")
_DASH_BULLET = re.compile(r"^\s*[-–—]\s+(?=\S)")
_RULE = re.compile(r"^[\s_\-=~*.·•|]{3,}$")
_PAGE = re.compile(r"^\s*(?:page\s+\d+(?:\s+(?:of|/)\s+\d+)?|\d+\s*/\s*\d+)\s*$", re.IGNORECASE)
_SPACED = re.compile(r"^(?:[A-Za-z]\s){3,}[A-Za-z]$")
_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").translate(_ZERO_WIDTH)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ").replace("\t", "    ")
    # Typographic punctuation to plain forms the pattern code can rely on.
    text = (text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
            .replace("−", "-").replace("‒", "-"))
    return text


def clean_lines(text: str) -> List[str]:
    """Lines with bullets normalised to one glyph, furniture removed and hyphenation repaired."""
    raw = normalize(text).split("\n")
    lines: List[str] = []
    for line in raw:
        stripped = line.rstrip()
        if not stripped.strip():
            lines.append("")
            continue
        if _RULE.match(stripped) or _PAGE.match(stripped):
            lines.append("")  # a rule is a soft paragraph break, not content
            continue
        if _SPACED.match(stripped.strip()):
            stripped = stripped.replace(" ", "")
        m = _BULLET_OPEN.match(stripped)
        if m and len(stripped) > m.end():
            stripped = BULLET + " " + stripped[m.end():]
        elif _DASH_BULLET.match(stripped):
            stripped = BULLET + " " + _DASH_BULLET.sub("", stripped, count=1)
        lines.append(stripped)
    return _join_hyphenated(lines)


def _join_hyphenated(lines: List[str]) -> List[str]:
    out: List[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        # "devel-" / "opment": a hyphen at the end of a long line followed by a lowercase start.
        if (len(line) > 40 and line.endswith("-") and not line.endswith(" -") and nxt[:1].islower()
                and not _BULLET_OPEN.match(nxt)):
            head, _, tail = nxt.partition(" ")
            out.append(line[:-1] + head + (" " + tail if tail else ""))
            i += 2
            continue
        out.append(line)
        i += 1
    return out


def is_bullet(line: str) -> bool:
    return line.lstrip().startswith(BULLET)


def strip_bullet(line: str) -> str:
    return line.lstrip().lstrip(BULLET).strip()
