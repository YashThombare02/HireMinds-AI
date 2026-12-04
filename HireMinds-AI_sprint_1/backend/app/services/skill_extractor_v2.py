"""
Taxonomy-driven skill extractor (V3).

Differences from the legacy extractor in ``skill_extractor.py``:

* One compiled pattern over the whole taxonomy instead of one regex search per
  alias, so cost no longer grows with the taxonomy size per resume.
* Aliases that are also ordinary words ("go", "swift", "r") need technical
  context, which removes the legacy false positives ("go to market").
* Typos and split words ("Javascipt", "Postgre SQL") are recovered with a
  conservative fuzzy match.
* Optional embedding match for phrases listed under SKILLS that the taxonomy
  does not know. Off unless a caller or setting turns it on; everything else
  works with no model, no network and no LLM key.
* Location weighting: a skill under SKILLS or EXPERIENCE outranks a passing
  mention in a summary or the education block.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from app.core.config import settings
from app.services.resume_sections import classify_line, split_sections
from app.services.skill_taxonomy import Taxonomy, load_taxonomy

logger = logging.getLogger(__name__)

SECTION_WEIGHTS: Dict[str, float] = {
    "skills": 1.0,
    "experience": 0.9,
    "projects": 0.9,
    "certifications": 0.8,
    "summary": 0.6,
    "achievements": 0.5,
    "education": 0.4,
    "header": 0.3,
    "other": 0.2,
}
_FUZZY_WEIGHT_FACTOR = 0.8
_EMBED_WEIGHT_FACTOR = 0.7
_FUZZY_MIN_KEY_LEN = 7

# Words that make a bare ambiguous alias ("go", "swift", "r") read as technology.
_TECH_CUES = re.compile(
    r"\b(?:programming|language|framework|library|developer|engineer|stack|using|used|built|build|"
    r"developed|backend|frontend|api|code|coding|scripting|experience (?:in|with)|proficient|skilled)\b",
    re.IGNORECASE,
)

Encoder = Callable[[Sequence[str]], "object"]


@dataclass
class SkillHit:
    name: str
    count: int = 0
    sections: Set[str] = field(default_factory=set)
    via: Set[str] = field(default_factory=set)       # exact | fuzzy | embedding
    first_pos: int = 10 ** 9
    base_weight: float = 0.0

    @property
    def weight(self) -> float:
        # Repetition helps a little, capped so keyword stuffing cannot dominate.
        return round(self.base_weight + 0.05 * min(self.count - 1, 4), 3)


def _key(text: str) -> str:
    """Comparison key: lowercase, separators collapsed to single spaces."""
    return re.sub(r"[\s\-]+", " ", text.strip().lower())


def _squash(text: str) -> str:
    """Fuzzy key: lowercase with every separator removed ("Postgre SQL" -> "postgresql")."""
    return re.sub(r"[\s\-._/]+", "", text.lower())


class _Index:
    """Everything derived from the taxonomy that matching needs, built once."""

    def __init__(self, taxonomy: Taxonomy):
        self.taxonomy = taxonomy
        self.alias_key_to_skill: Dict[str, str] = {}
        self.ambiguous_keys: Set[str] = set()
        for skill in taxonomy.skills.values():
            for alias in skill.aliases:
                k = _key(alias)
                self.alias_key_to_skill.setdefault(k, skill.name)
                if alias in skill.ambiguous:
                    self.ambiguous_keys.add(k)
        self.pattern = self._compile(self.alias_key_to_skill.keys())
        # Fuzzy targets: squashed long aliases, bucketed by first character.
        self.fuzzy: Dict[str, List[Tuple[str, str]]] = {}
        self.exact_squashed: Dict[str, str] = {}
        for k, name in self.alias_key_to_skill.items():
            if k in self.ambiguous_keys:
                continue
            squashed = _squash(k)
            self.exact_squashed.setdefault(squashed, name)
            # Typo targets are single-word aliases only: letting a 3-word window
            # fuzzy-match a long phrase turned "recognition award for reliability"
            # into Amazon SageMaker.
            if len(squashed) >= _FUZZY_MIN_KEY_LEN and " " not in k:
                self.fuzzy.setdefault(squashed[0], []).append((squashed, name))

    @staticmethod
    def _compile(keys) -> "re.Pattern[str]":
        parts = []
        if not keys:
            return re.compile(r"(?!x)x")  # an empty taxonomy matches nothing
        for alias in sorted(keys, key=len, reverse=True):
            parts.append(re.escape(alias).replace(r"\ ", r"[\s\-]+"))
        # Same boundary rule as the legacy extractor so c++, c#, .net keep working.
        return re.compile(r"(?<![\w#+])(?:" + "|".join(parts) + r")(?![\w#+])", re.IGNORECASE)


@lru_cache(maxsize=1)
def _default_index() -> _Index:
    return _Index(load_taxonomy())


def _section_spans(text: str) -> List[Tuple[int, int, str]]:
    """(start, end, section) for each stretch of text, found line by line."""
    spans: List[Tuple[int, int, str]] = []
    current, pos = "header", 0
    for line in text.splitlines(keepends=True):
        heading, inline = classify_line(line.strip(), current)
        if heading:
            current = heading
            # A bare heading line belongs to the section it opens; either way the
            # line itself is attributed to that section.
        spans.append((pos, pos + len(line), current))
        pos += len(line)
    return spans


def _section_at(spans: List[Tuple[int, int, str]], pos: int) -> str:
    for start, end, name in spans:
        if start <= pos < end:
            return name
    return spans[-1][2] if spans else "header"


def _line_bounds(text: str, pos: int) -> Tuple[int, int]:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return start, len(text) if end == -1 else end


def _record(hits: Dict[str, SkillHit], name: str, section: str, pos: int, via: str, factor: float = 1.0) -> None:
    hit = hits.setdefault(name, SkillHit(name=name))
    hit.count += 1
    hit.sections.add(section)
    hit.via.add(via)
    hit.first_pos = min(hit.first_pos, pos)
    hit.base_weight = max(hit.base_weight, SECTION_WEIGHTS.get(section, 0.3) * factor)


def _exact_pass(text: str, index: _Index, spans) -> Tuple[Dict[str, SkillHit], List[Tuple[int, int]]]:
    hits: Dict[str, SkillHit] = {}
    covered: List[Tuple[int, int]] = []
    pending_ambiguous: List[Tuple[re.Match, str]] = []

    for match in index.pattern.finditer(text):
        key = _key(match.group(0))
        name = index.alias_key_to_skill.get(key)
        if name is None:  # hyphen/space variants that normalise differently
            name = index.alias_key_to_skill.get(key.replace(" ", "-"))
        if name is None:
            continue
        if key in index.ambiguous_keys:
            pending_ambiguous.append((match, name))
            continue
        _record(hits, name, _section_at(spans, match.start()), match.start(), "exact")
        covered.append((match.start(), match.end()))

    # Ambiguous aliases are judged once the unambiguous evidence is known.
    for match, name in pending_ambiguous:
        raw = match.group(0)
        section = _section_at(spans, match.start())
        # A bare lowercase "go" or "swift" is almost always the English word.
        if raw == raw.lower() and not any(ch in raw for ch in "0123456789+#."):
            if len(raw) <= 4 or raw.isalpha():
                continue
        ls, le = _line_bounds(text, match.start())
        line = text[ls:le]
        other_skill_on_line = any(
            ls <= s < le and not (s <= match.start() < e) for s, e in covered
        )
        if section == "skills" or other_skill_on_line or _TECH_CUES.search(line):
            _record(hits, name, section, match.start(), "exact")
            covered.append((match.start(), match.end()))
    return hits, covered


def _fuzzy_pass(text: str, index: _Index, spans, covered, hits, cutoff: float) -> None:
    token_re = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]*")
    line_start = 0
    for line in text.splitlines(keepends=True):
        tokens = [(m.start() + line_start, m.end() + line_start, m.group(0)) for m in token_re.finditer(line)]
        for i in range(len(tokens)):
            for n in (1, 2, 3):
                if i + n > len(tokens):
                    break
                start, end = tokens[i][0], tokens[i + n - 1][1]
                if any(s < end and start < e for s, e in covered):
                    continue
                squashed = _squash(text[start:end])
                if len(squashed) < _FUZZY_MIN_KEY_LEN:
                    continue
                name = index.exact_squashed.get(squashed)
                via = "exact"
                if name is None and n == 1:
                    best, best_ratio = None, 0.0
                    for candidate, cname in index.fuzzy.get(squashed[0], ()):
                        if abs(len(candidate) - len(squashed)) > 2:
                            continue
                        matcher = SequenceMatcher(None, squashed, candidate)
                        if matcher.real_quick_ratio() < cutoff or matcher.quick_ratio() < cutoff:
                            continue
                        ratio = matcher.ratio()
                        if ratio >= cutoff and ratio > best_ratio:
                            best, best_ratio = cname, ratio
                    name, via = best, "fuzzy"
                if name is None:
                    continue
                _record(hits, name, _section_at(spans, start), start, via, _FUZZY_WEIGHT_FACTOR)
                covered.append((start, end))
        line_start += len(line)


def _embedding_pass(text: str, index: _Index, spans, covered, hits, encoder: Encoder, threshold: float) -> None:
    import numpy as np

    skills_text = split_sections(text).get("skills", "")
    if not skills_text:
        return
    items: List[str] = []
    for chunk in re.split(r"[,;|•·\n]+", skills_text):
        chunk = chunk.strip(" -*\t")
        if 2 <= len(chunk) <= 40 and len(chunk.split()) <= 4 and not index.pattern.fullmatch(chunk):
            if _key(chunk) not in index.alias_key_to_skill and chunk not in items:
                items.append(chunk)
    if not items:
        return
    names = list(index.taxonomy.skills)
    name_vectors = np.asarray(encoder(names), dtype=float)
    item_vectors = np.asarray(encoder(items), dtype=float)
    scores = item_vectors @ name_vectors.T
    for row, item in enumerate(items):
        best = int(scores[row].argmax())
        if float(scores[row][best]) >= threshold:
            pos = text.find(item)
            _record(hits, names[best], "skills", max(pos, 0), "embedding", _EMBED_WEIGHT_FACTOR)


def _default_encoder() -> Optional[Encoder]:
    try:
        from app.services.semantic_matcher import _get_model

        model = _get_model()
        return lambda texts: model.encode(
            list(texts), convert_to_numpy=True, show_progress_bar=False, normalize_embeddings=True
        )
    except Exception as exc:  # noqa: BLE001 - the extractor must work without the model
        logger.warning("Embedding skill match unavailable: %s", exc)
        return None


def extract_skill_hits(
    text: str,
    *,
    taxonomy: Optional[Taxonomy] = None,
    fuzzy: bool = True,
    encoder: Optional[Encoder] = None,
    use_embeddings: Optional[bool] = None,
) -> Dict[str, SkillHit]:
    """All skills found in ``text`` with where, how often and how they were found."""
    if not text or not text.strip():
        return {}
    index = _Index(taxonomy) if taxonomy is not None else _default_index()
    spans = _section_spans(text)
    hits, covered = _exact_pass(text, index, spans)
    if fuzzy:
        _fuzzy_pass(text, index, spans, covered, hits, settings.SKILL_FUZZY_MATCH_CUTOFF)
    if use_embeddings is None:
        use_embeddings = encoder is not None or settings.SKILL_EMBEDDING_MATCH_ENABLED
    if use_embeddings:
        encoder = encoder or _default_encoder()
        if encoder is not None:
            try:
                _embedding_pass(text, index, spans, covered, hits, encoder, settings.SKILL_EMBEDDING_MATCH_THRESHOLD)
            except Exception as exc:  # noqa: BLE001 - a model failure must not lose the exact matches
                logger.warning("Embedding skill match failed: %s", exc)
    return hits


def extract_skills(text: str, **kwargs) -> List[str]:
    """Canonical skill names, strongest evidence first (ties keep reading order)."""
    hits = extract_skill_hits(text, **kwargs)
    ranked = sorted(hits.values(), key=lambda h: (-h.weight, h.first_pos))
    return [h.name for h in ranked]
