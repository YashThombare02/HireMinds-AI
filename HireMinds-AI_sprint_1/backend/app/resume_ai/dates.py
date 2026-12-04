"""
Date-range reading for resumes.

Handles "Jan 2020 - Present", "January 2020 to Dec 2022", "06/2019 – 03/2021", "2019-06 - 2021-03",
"Jun'19 – Aug'20", "Sept. 2018 - 2019", "Summer 2021", "2018 - 2021", "Since 2020", "2020 – ongoing".

Month counts are inclusive ("Jan 2020 - Dec 2020" is 12 months). Two year-only ends are counted as
whole years ("2019 - 2021" is 24 months, not 36), because that is how the candidate means it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Optional, Tuple

YM = Tuple[int, int]

_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
_SEASONS = {"spring": 3, "summer": 6, "fall": 9, "autumn": 9, "winter": 12}
_MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_SEASON = r"(?:spring|summer|fall|autumn|winter)"
_YEAR = r"(?:19|20)\d{2}"
_L, _R = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"

# One side of a range.
_DATE = (
    rf"(?:{_MON}\.?\s*,?\s*'?\s*{_YEAR}"          # Jan 2020, January, 2020, Sept. 2020
    rf"|{_MON}\.?\s*['’]\s*\d{{2}}"           # Jun'21
    rf"|{_MON}\.?\s*-\s*\d{{2}}(?!\d)"             # Jun-21
    rf"|{_SEASON}\s*,?\s*{_YEAR}"                  # Summer 2021
    rf"|\d{{1,2}}\s*[/.\-]\s*{_YEAR}"              # 06/2020, 6.2020
    rf"|{_YEAR}\s*[/.\-]\s*\d{{1,2}}(?!\d)"        # 2020-06
    rf"|{_YEAR})"
)
_PRESENT = r"(?:present|current(?:ly)?|now|ongoing|till\s+date|to\s+date|till\s+now|date|today|till\s+present|continuing)"
_SEP = r"\s*(?:-{1,3}|[?�]|–|—|\bto\b|\buntil\b|\btill\b|through)\s*"

RANGE_RE = re.compile(
    rf"{_L}(?P<start>{_DATE}){_SEP}(?P<end>{_DATE}|{_PRESENT}){_R}"
    # "From June 2016 to February 2019" is a closed range; only a bare "Since/From X" runs to today.
    rf"|{_L}(?:since|from)\s+(?P<since>{_DATE}){_R}(?!{_SEP}(?:{_DATE}|{_PRESENT}))",
    re.IGNORECASE,
)
_SINGLE_RE = re.compile(rf"{_L}(?P<d>{_DATE}){_R}", re.IGNORECASE)


@dataclass
class DateRange:
    start: YM
    end: YM
    is_current: bool
    months: int
    span: Tuple[int, int]
    year_only: bool

    def iso(self) -> Tuple[str, str]:
        return f"{self.start[0]:04d}-{self.start[1]:02d}", f"{self.end[0]:04d}-{self.end[1]:02d}"


def parse_ym(token: str) -> Optional[Tuple[int, Optional[int]]]:
    """(year, month) of one date token; month None for a bare year."""
    t = token.strip().lower().replace("’", "'")
    t = re.sub(r"\s+", " ", t)
    m = re.fullmatch(rf"({_MON})\.?\s*,?\s*'?\s*({_YEAR})", t)
    if m:
        return int(m.group(2)), _MONTHS[m.group(1)[:3]]
    m = re.fullmatch(rf"({_MON})\.?\s*['-]\s*(\d{{2}})", t)
    if m:
        yy = int(m.group(2))
        return (2000 + yy if yy <= 69 else 1900 + yy), _MONTHS[m.group(1)[:3]]
    m = re.fullmatch(rf"({_SEASON})\s*,?\s*({_YEAR})", t)
    if m:
        return int(m.group(2)), _SEASONS[m.group(1)]
    m = re.fullmatch(rf"(\d{{1,2}})\s*[/.\-]\s*({_YEAR})", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(2)), int(m.group(1))
    m = re.fullmatch(rf"({_YEAR})\s*[/.\-]\s*(\d{{1,2}})", t)
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(1)), int(m.group(2))
    m = re.fullmatch(_YEAR, t)
    if m:
        return int(t), None
    return None


def _months(a: YM, b: YM) -> int:
    return max(0, (b[0] - a[0]) * 12 + (b[1] - a[1]) + 1)


def find_range(line: str, today: Optional[date] = None) -> Optional[DateRange]:
    """The first date range in ``line``, or None. A range ending before it starts is rejected."""
    today = today or date.today()
    now: YM = (today.year, today.month)
    for match in RANGE_RE.finditer(line):
        if match.group("since"):
            s = parse_ym(match.group("since"))
            if not s or s[0] > now[0]:
                continue
            start = (s[0], s[1] or 1)
            return DateRange(start, now, True, _months(start, now), match.span(), s[1] is None)
        s = parse_ym(match.group("start"))
        end_raw = match.group("end").strip().lower()
        current = re.fullmatch(_PRESENT, end_raw, re.IGNORECASE) is not None
        e = None if current else parse_ym(end_raw)
        if s is None or (not current and e is None):
            continue
        if current:
            start = (s[0], s[1] or 1)
            end = now
            if start > end:
                continue
            return DateRange(start, end, True, _months(start, end), match.span(), s[1] is None)
        ys, ms = s
        ye, me = e
        if ye < ys:
            continue
        if ms is None and me is None:
            if ye == ys:
                start, end = (ys, 1), (ys, 6)
            else:
                start, end = (ys, 1), (ye - 1, 12)
            return DateRange(start, end, False, _months(start, end), match.span(), True)
        start = (ys, ms or 1)
        end = (ye, me or (6 if ms else 12))
        if end < start:
            continue
        # Never run past today: "Jan 2026 - Dec 2027" is not future experience.
        end = min(end, now)
        if end < start:
            continue
        return DateRange(start, end, False, _months(start, end), match.span(), ms is None or me is None)
    return None


def find_single_year(line: str) -> Optional[int]:
    m = re.search(rf"{_L}({_YEAR}){_R}", line)
    return int(m.group(1)) if m else None


def total_months(ranges) -> int:
    """Months covered by (start, end) pairs with overlaps and touching spans counted once."""
    spans = sorted((r.start, r.end) for r in ranges)
    total, cur_s, cur_e = 0, None, None
    for s, e in spans:
        if cur_e is None:
            cur_s, cur_e = s, e
            continue
        nxt = (cur_e[0] + 1, 1) if cur_e[1] == 12 else (cur_e[0], cur_e[1] + 1)
        if s > nxt:
            total += _months(cur_s, cur_e)
            cur_s, cur_e = s, e
        elif e > cur_e:
            cur_e = e
    if cur_e is not None:
        total += _months(cur_s, cur_e)
    return total


_SEASON_RE = re.compile(rf"{_L}(?P<d>{_SEASON}\s*,?\s*{_YEAR}){_R}", re.IGNORECASE)
_LONE_RE = re.compile(rf"(?P<d>{_MON}\.?\s*,?\s*'?\s*{_YEAR}|{_MON}\.?\s*['’]\s*\d{{2}}){_R}\s*$", re.IGNORECASE)


def find_point(line: str, today: Optional[date] = None) -> Optional[DateRange]:
    """
    A single dated moment rather than a range: "Summer 2025" (an internship season, three months) or a
    lone "Jun 2023" closing a header line (one month). Only used for work-history headers.
    """
    today = today or date.today()
    now: YM = (today.year, today.month)
    m = _SEASON_RE.search(line)
    if m:
        ym = parse_ym(m.group("d"))
        if ym and ym[1]:
            start = (ym[0], ym[1])
            end_idx = start[0] * 12 + start[1] - 1 + 2
            end = min((end_idx // 12, end_idx % 12 + 1), now)
            if end >= start:
                return DateRange(start, end, False, _months(start, end), m.span(), False)
    m = _LONE_RE.search(line.strip())
    if m and len(line) < 100:
        ym = parse_ym(m.group("d"))
        if ym and ym[1]:
            start = (ym[0], ym[1])
            if start <= now:
                off = line.strip()
                return DateRange(start, start, False, 1, (len(off) - len(m.group(0)), len(off)), False)
    return None
